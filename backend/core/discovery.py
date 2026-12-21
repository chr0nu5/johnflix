"""
Discovery engine - the anti "homepage death" toolbox.

Pure, testable logic behind /discovery/* and the extra home rails:

- coverage:        how much of each library the user has actually explored
- explore_deck:    swipe deck of unseen titles, stratified by genre+decade
- surprise_pick:   one deterministic-per-day pick with a human reason
- hidden_gems:     highly rated, rarely watched, never seen by the user
- vault:           old (release or import date) quality titles never touched
- genre_roulette:  a daily genre drawn from the user's least explored ones
- collections:     franchise clusters by title prefix + public playlists
- extra_rails:     daily deterministic rotation of the rails above
- impressions:     7-day Redis sets used for anti-repetition

Determinism contract: every "daily" choice is seeded with
SHA1(f"{user.id}:{date}[:salt]") so the output is stable within a day and
rotates the next day.

Hidden mode: every candidate queryset goes through
``core.visibility.filter_visible`` - regular users can never receive hidden
items, superusers in hidden mode receive ONLY hidden items.

Serialization: items reuse ``serialize_home_movie`` from core.views (late
import to avoid a module cycle) so every surface shares the home-feed shape.
"""

import hashlib
import random
import re
import statistics
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Prefetch, Q
from django.utils import timezone
from shared import cache as shared_cache

from .models import (
    Content,
    Episode,
    Movie,
    Playlist,
    Progress,
    UserInteractionSignal,
    WatchList,
)
from .visibility import filter_visible

# Signals that mean the user actually engaged with playback.
SEEN_SIGNAL_TYPES = ("play_start", "watch_completed")

# Vault thresholds: released long ago OR sitting in the library for ages.
VAULT_RELEASE_YEARS = 15
VAULT_LIBRARY_YEARS = 2
VAULT_MIN_RATING = 6.5

SURPRISE_MIN_RATING = 6.5
GEMS_MIN_RATING = 7.0

MAX_EXTRA_RAILS_PER_DAY = 5
MIN_RAIL_ITEMS_AFTER_IMPRESSION_FILTER = 4
# Collections outnumber the curated rails by an order of magnitude, so a plain
# hash ordering over the combined pool would fill every slot with franchises.
# Cap them so the discovery rails always get a seat.
MAX_COLLECTION_RAILS_PER_DAY = 2
SMART_RAIL_IDS = ("hidden_gems", "vault", "genre_roulette")

IMPRESSION_TTL_SECONDS = 60 * 60 * 24 * 8  # 8 days
IMPRESSION_WINDOW_DAYS = 7

ROMAN_NUMERALS = {
    "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII",
}

REASON_TAG_HIDDEN_GEM = "hidden_gem"
REASON_TAG_VAULT = "vault"
REASON_TAG_GENRE_STRETCH = "genre_stretch"
REASON_TAG_CROWD_PLEASER = "crowd_pleaser"


# --------------------------------------------------------------------------
# Seeds / dates
# --------------------------------------------------------------------------

def _today(today=None):
    return today or timezone.localdate()


def _seed(*parts) -> int:
    """Deterministic integer seed: SHA1 of ':'-joined parts."""
    raw = ":".join(str(p) for p in parts)
    return int(hashlib.sha1(raw.encode("utf-8")).hexdigest(), 16)


def _rail_sort_key(user_id, day, rail_id) -> str:
    return hashlib.sha1(
        f"{user_id}:{day.isoformat()}:{rail_id}".encode("utf-8")
    ).hexdigest()


def _rotate_items(items, user_id, rotation_slot, salt):
    """Rotate a rail without destroying its curated relative order."""
    values = list(items)
    if len(values) < 2:
        return values
    offset = _seed(user_id, rotation_slot, salt) % len(values)
    return values[offset:] + values[:offset]


# --------------------------------------------------------------------------
# Impressions (Redis 7-day sets; graceful no-op when Redis is unavailable)
# --------------------------------------------------------------------------

def _impression_key(user_id, day) -> str:
    prefix = getattr(settings, "CACHE_KEY_PREFIX", "nova")
    return f"{prefix}:impr:{user_id}:{day.strftime('%Y%m%d')}"


def _cache():
    """Late attribute lookup so test mocks of shared.cache.redis_cache apply."""
    return shared_cache.redis_cache


def record_impressions(user, hashes, today=None) -> int:
    """SADD hashes into the user's daily impression set (TTL 8 days)."""
    cache = _cache()
    clean = [str(h) for h in hashes if h]
    if not getattr(cache, "enabled", False) or not clean:
        return 0
    key = _impression_key(user.id, _today(today))
    try:
        added = cache.redis_client.sadd(key, *clean)
        cache.redis_client.expire(key, IMPRESSION_TTL_SECONDS)
        return int(added)
    except Exception:
        return 0


def impressed_hashes(user, today=None) -> set:
    """Union of the user's impression sets for the last 7 days."""
    cache = _cache()
    if not getattr(cache, "enabled", False):
        return set()
    day = _today(today)
    keys = [
        _impression_key(user.id, day - timedelta(days=offset))
        for offset in range(IMPRESSION_WINDOW_DAYS)
    ]
    try:
        members = cache.redis_client.sunion(keys)
    except Exception:
        return set()
    return {
        member.decode("utf-8") if isinstance(member, bytes) else str(member)
        for member in members
    }


# --------------------------------------------------------------------------
# Seen sets
# --------------------------------------------------------------------------

def seen_movie_ids(user) -> set:
    """Movies the user actually engaged with (Progress or play signals)."""
    ids = set(
        Progress.objects.filter(user=user, movie__isnull=False)
        .values_list("movie_id", flat=True)
    )
    ids |= set(
        UserInteractionSignal.objects.filter(
            user=user, movie__isnull=False, signal_type__in=SEEN_SIGNAL_TYPES
        ).values_list("movie_id", flat=True)
    )
    return ids


def seen_episode_ids(user) -> set:
    ids = set(
        Progress.objects.filter(user=user, episode__isnull=False)
        .values_list("episode_id", flat=True)
    )
    ids |= set(
        UserInteractionSignal.objects.filter(
            user=user, episode__isnull=False, signal_type__in=SEEN_SIGNAL_TYPES
        ).values_list("episode_id", flat=True)
    )
    return ids


def _touched_movie_ids(user) -> set:
    """Any trace of the user on a movie: progress, watchlist or any signal."""
    ids = seen_movie_ids(user)
    ids |= set(
        WatchList.objects.filter(user=user, movie__isnull=False)
        .values_list("movie_id", flat=True)
    )
    ids |= set(
        UserInteractionSignal.objects.filter(user=user, movie__isnull=False)
        .values_list("movie_id", flat=True)
    )
    return ids


# --------------------------------------------------------------------------
# Serialization (home-feed shape, shared with /home/feed/)
# --------------------------------------------------------------------------

def _serializer_ctx(user):
    from core.views import serialize_home_movie  # late import: avoids cycle

    watchlist_hashes = set(
        WatchList.objects.filter(user=user, movie__isnull=False)
        .values_list("movie__hash", flat=True)
    )
    return serialize_home_movie, watchlist_hashes


def _serialize(ctx, movie, reason=None, reason_tag=None, **extra):
    serialize_home_movie, watchlist_hashes = ctx
    item = serialize_home_movie(
        movie,
        watchlist_hashes=watchlist_hashes,
        reason=reason,
        reason_tag=reason_tag,
    )
    item.update(extra)
    return item


def _visible_movies(hidden_mode):
    return filter_visible(Movie.objects.all(), hidden_mode=hidden_mode)


def _pct(seen, total) -> float:
    if not total:
        return 0.0
    return round(seen * 100.0 / total, 1)


# --------------------------------------------------------------------------
# Coverage
# --------------------------------------------------------------------------

def _genre_rows(user, hidden_mode, seen_ids=None):
    """Per-genre (total, seen, pct) over visible movies, worst explored first."""
    if seen_ids is None:
        seen_ids = seen_movie_ids(user)
    movies_qs = _visible_movies(hidden_mode)
    if hidden_mode:
        # Hidden-library movies commonly carry public genres; keep them.
        movies_qs = movies_qs.filter(genre__isnull=False)
    else:
        movies_qs = movies_qs.filter(genre__hidden=False)
    annotations = {"total": Count("id", distinct=True)}
    if seen_ids:
        annotations["seen"] = Count(
            "id", filter=Q(id__in=seen_ids), distinct=True
        )
    rows = movies_qs.values("genre__hash", "genre__name").annotate(**annotations)
    stats = [
        {
            "hash": row["genre__hash"],
            "name": row["genre__name"],
            "seen": row.get("seen", 0),
            "total": row["total"],
            "pct": _pct(row.get("seen", 0), row["total"]),
        }
        for row in rows
        if row["total"]
    ]
    stats.sort(key=lambda row: (row["pct"], -row["total"], row["name"] or ""))
    return stats


def coverage(user, hidden_mode=False) -> dict:
    """Exploration meter: movies library + one library per Content."""
    seen_movies = seen_movie_ids(user)
    seen_episodes = seen_episode_ids(user)

    movies_qs = _visible_movies(hidden_mode)
    movie_total = movies_qs.count()
    movie_seen = (
        movies_qs.filter(id__in=seen_movies).count() if seen_movies else 0
    )

    libraries = [
        {
            "key": "movies",
            "label": "Movies",
            "seen": movie_seen,
            "total": movie_total,
            "pct": _pct(movie_seen, movie_total),
        }
    ]

    episodes_qs = filter_visible(Episode.objects.all(), hidden_mode=hidden_mode)
    contents = filter_visible(
        Content.objects.all(), hidden_mode=hidden_mode
    ).order_by("name")
    counts = {
        row["season__media__content_id"]: row
        for row in episodes_qs.order_by().values("season__media__content_id").annotate(
            total=Count("id"), seen=Count("id", filter=Q(id__in=seen_episodes))
        )
    }
    for content in contents:
        if content.pk not in counts:
            continue
        total = counts[content.pk]["total"]
        seen = counts[content.pk]["seen"]
        libraries.append(
            {
                "key": content.hash,
                "label": content.name,
                "seen": seen,
                "total": total,
                "pct": _pct(seen, total),
            }
        )

    overall_seen = sum(lib["seen"] for lib in libraries)
    overall_total = sum(lib["total"] for lib in libraries)

    return {
        "overall": {
            "seen": overall_seen,
            "total": overall_total,
            "pct": _pct(overall_seen, overall_total),
        },
        "libraries": libraries,
        "least_explored_genres": _genre_rows(user, hidden_mode, seen_movies)[:5],
    }


# --------------------------------------------------------------------------
# Explore deck
# --------------------------------------------------------------------------

def _decade(movie):
    if movie.date:
        return movie.date.year // 10 * 10
    return None


def explore_deck(user, hidden_mode=False, limit=20, today=None) -> list:
    """
    Swipe deck of unseen titles.

    Stratified sampling: candidates are grouped by (primary genre, decade),
    each stratum is shuffled, then strata are drained round-robin. Both
    shuffles use the user's daily seed, so the deck is stable within a day.
    Items impressed in the last 7 days are excluded up front.
    """
    day = _today(today)
    seen = seen_movie_ids(user)
    impressed = impressed_hashes(user, today=day)

    candidates_qs = _visible_movies(hidden_mode).prefetch_related("genre", "tag")
    if seen:
        candidates_qs = candidates_qs.exclude(id__in=seen)
    if impressed:
        candidates_qs = candidates_qs.exclude(hash__in=impressed)
    candidates = list(candidates_qs)
    if not candidates:
        return []

    strata = defaultdict(list)
    for movie in candidates:
        genres = list(movie.genre.all())
        genre_key = genres[0].hash if genres else "none"
        strata[(genre_key, _decade(movie))].append(movie)

    rng = random.Random(_seed(user.id, day.isoformat()))
    buckets = [strata[key] for key in sorted(strata.keys(), key=str)]
    for bucket in buckets:
        bucket.sort(key=lambda m: m.hash)
        rng.shuffle(bucket)
    rng.shuffle(buckets)

    picked = []
    while buckets and len(picked) < limit:
        next_round = []
        for bucket in buckets:
            if len(picked) >= limit:
                break
            picked.append(bucket.pop())
            if bucket:
                next_round.append(bucket)
        buckets = next_round

    least_explored = {
        row["hash"]: row["name"]
        for row in _genre_rows(user, hidden_mode, seen)[:5]
    }
    ctx = _serializer_ctx(user)
    deck = []
    for movie in picked:
        genres = list(movie.genre.all())
        primary = genres[0] if genres else None
        if primary is not None and primary.hash in least_explored:
            reason = f"Unexplored: {primary.name}"
        elif _decade(movie) is not None:
            reason = f"From the {_decade(movie)}s"
        else:
            reason = "Uncharted pick"
        deck.append(_serialize(ctx, movie, deck_reason=reason))
    return deck


# --------------------------------------------------------------------------
# Surprise pick
# --------------------------------------------------------------------------

def _median_views(hidden_mode) -> float:
    values = list(_visible_movies(hidden_mode).values_list("views", flat=True))
    if not values:
        return 0.0
    return float(statistics.median(values))


def _rarely_watched_q(median) -> Q:
    """
    "Below the catalog median" views. When the median itself is 0 (more
    than half the catalog was never opened) a strict < would match nothing,
    so fall back to views == 0, which keeps the same meaning.
    """
    if median > 0:
        return Q(views__lt=median)
    return Q(views__lte=0)


def _is_rarely_watched(views, median) -> bool:
    if median > 0:
        return views < median
    return views <= 0


def surprise_pick(user, hidden_mode=False, today=None):
    """
    One good unseen title per day, deterministic via SHA1(user.id:date).
    Returns {"pick", "reason", "reason_tag"} or None when out of candidates.
    """
    day = _today(today)
    seen = seen_movie_ids(user)
    qs = (
        _visible_movies(hidden_mode)
        .filter(tmdb_rating__gte=SURPRISE_MIN_RATING)
        .prefetch_related("genre", "tag")
    )
    if seen:
        qs = qs.exclude(id__in=seen)
    candidates = sorted(qs, key=lambda m: m.hash)
    if not candidates:
        return None

    rng = random.Random(_seed(user.id, day.isoformat()))
    movie = rng.choice(candidates)

    genres = list(movie.genre.all())
    primary = genres[0] if genres else None
    genre_name = (primary.name if primary else "title").lower()
    least_explored = {
        row["hash"] for row in _genre_rows(user, hidden_mode, seen)[:5]
    }
    rating = movie.tmdb_rating or 0.0

    if rating >= GEMS_MIN_RATING and _is_rarely_watched(
        movie.views, _median_views(hidden_mode)
    ):
        reason_tag = REASON_TAG_HIDDEN_GEM
        reason = f"Highly rated {genre_name} you never opened"
    elif movie.date and movie.date.year <= day.year - VAULT_RELEASE_YEARS:
        reason_tag = REASON_TAG_VAULT
        reason = f"A {movie.date.year} pick straight from the vault"
    elif primary is not None and primary.hash in least_explored:
        reason_tag = REASON_TAG_GENRE_STRETCH
        reason = f"Stretch your taste: {primary.name}"
    else:
        reason_tag = REASON_TAG_CROWD_PLEASER
        reason = f"Crowd pleaser rated {rating:.1f}"

    ctx = _serializer_ctx(user)
    return {
        "pick": _serialize(ctx, movie),
        "reason": reason,
        "reason_tag": reason_tag,
    }


# --------------------------------------------------------------------------
# Hidden gems / vault / roulette
# --------------------------------------------------------------------------

def hidden_gems(user, hidden_mode=False, limit=12) -> list:
    """tmdb_rating >= 7, catalog views below the median, unseen by the user."""
    median = _median_views(hidden_mode)
    seen = seen_movie_ids(user)
    qs = (
        _visible_movies(hidden_mode)
        .filter(tmdb_rating__gte=GEMS_MIN_RATING)
        .filter(_rarely_watched_q(median))
        .order_by("-tmdb_rating", "views", "hash")
        .prefetch_related("genre", "tag")
    )
    if seen:
        qs = qs.exclude(id__in=seen)
    if limit is not None:
        qs = qs[:limit]
    ctx = _serializer_ctx(user)
    return [
        _serialize(
            ctx,
            movie,
            reason=f"Rated {movie.tmdb_rating:.1f} · rarely watched",
            reason_tag=REASON_TAG_HIDDEN_GEM,
        )
        for movie in qs
    ]


def vault(user, hidden_mode=False, limit=12, today=None) -> list:
    """
    Quality titles the user never touched (no progress, watchlist or signal),
    either released 15+ years ago or sitting in the library for 2+ years.
    """
    day = _today(today)
    release_cutoff = day - timedelta(days=365 * VAULT_RELEASE_YEARS)
    library_cutoff = timezone.now() - timedelta(days=365 * VAULT_LIBRARY_YEARS)
    touched = _touched_movie_ids(user)
    qs = (
        _visible_movies(hidden_mode)
        .filter(tmdb_rating__gte=VAULT_MIN_RATING)
        .filter(Q(date__lt=release_cutoff) | Q(created_date__lt=library_cutoff))
        .order_by("-tmdb_rating", "date", "hash")
        .prefetch_related("genre", "tag")
    )
    if touched:
        qs = qs.exclude(id__in=touched)
    if limit is not None:
        qs = qs[:limit]
    ctx = _serializer_ctx(user)
    items = []
    for movie in qs:
        if movie.date and movie.date < release_cutoff:
            reason = f"From {movie.date.year} · still unseen"
        else:
            reason = "In the library for ages · still unseen"
        items.append(
            _serialize(ctx, movie, reason=reason, reason_tag=REASON_TAG_VAULT)
        )
    return items


def genre_roulette(user, hidden_mode=False, limit=12, today=None):
    """
    Daily genre draw among the user's least explored genres that still have
    unseen items. Deterministic via SHA1(user.id:date:roulette).
    Returns {"id", "title", "genre", "items", "total"} or None.
    """
    day = _today(today)
    seen = seen_movie_ids(user)
    rows = [
        row for row in _genre_rows(user, hidden_mode, seen)[:5]
        if row["seen"] < row["total"]
    ]
    if not rows:
        return None

    rng = random.Random(_seed(user.id, day.isoformat(), "roulette"))
    chosen = rng.choice(sorted(rows, key=lambda row: row["hash"]))

    qs = (
        _visible_movies(hidden_mode)
        .filter(genre__hash=chosen["hash"])
        .prefetch_related("genre", "tag")
    )
    if seen:
        qs = qs.exclude(id__in=seen)
    movies = sorted(qs, key=lambda m: m.hash)
    if not movies:
        return None
    rng.shuffle(movies)
    total = len(movies)
    if limit is not None:
        movies = movies[:limit]

    ctx = _serializer_ctx(user)
    return {
        "id": "genre_roulette",
        "title": f"Tonight: {chosen['name']}",
        "genre": {"hash": chosen["hash"], "name": chosen["name"]},
        "items": [
            _serialize(
                ctx,
                movie,
                reason=f"Tonight's genre: {chosen['name']}",
                reason_tag=REASON_TAG_GENRE_STRETCH,
            )
            for movie in movies
        ],
        "total": total,
    }


# --------------------------------------------------------------------------
# Collections (franchise clusters + public playlists)
# --------------------------------------------------------------------------

def _collection_prefix(title):
    """Franchise prefix: text before ':' / ' - ' or a trailing number/roman."""
    text = (title or "").strip()
    if not text:
        return None
    for separator in (":", " - "):
        index = text.find(separator)
        if index > 1:
            return text[:index].strip()
    parts = text.split()
    if len(parts) >= 2:
        last = parts[-1].strip(".,")
        if last.isdigit() or last.upper() in ROMAN_NUMERALS:
            return " ".join(parts[:-1]).strip()
    return None


def _collection_slug(prefix) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", prefix.casefold()).strip("-")
    return slug or "untitled"


def collections(hidden_mode=False) -> list:
    """
    Franchise clusters (>=3 movies sharing a title prefix) plus public
    playlists (user=None). Each entry:
    {"id": "collection:<key>", "title": ..., "movie_ids": [...]}.
    """
    movies = list(
        _visible_movies(hidden_mode)
        .only("id", "hash", "title", "date", "created_date")
        .order_by("date", "created_date")
    )
    clusters = defaultdict(list)
    labels = {}
    for movie in movies:
        prefix = _collection_prefix(movie.title)
        if not prefix:
            continue
        key = prefix.casefold()
        clusters[key].append(movie.id)
        labels.setdefault(key, prefix)

    if clusters:
        # A movie titled exactly like the prefix belongs to the franchise
        # (e.g. "Alien" joins the "Alien: ..." cluster).
        for movie in movies:
            key = (movie.title or "").strip().casefold()
            if key in clusters and movie.id not in clusters[key]:
                clusters[key].append(movie.id)

    result = []
    position = {m.pk: index for index, m in enumerate(movies)}
    for key in sorted(clusters.keys()):
        movie_ids = sorted(clusters[key], key=position.get)
        if len(movie_ids) < 3:
            continue
        label = labels[key]
        result.append(
            {
                "id": f"collection:{_collection_slug(label)}",
                "title": f"Collection: {label}",
                "movie_ids": movie_ids,
            }
        )

    playlists = (
        Playlist.objects.filter(user=None, hidden=hidden_mode)
        .order_by("name")
        .prefetch_related(Prefetch(
            "movies", queryset=_visible_movies(hidden_mode).only("id").order_by("date", "created_date"),
            to_attr="collection_titles",
        ))
    )
    for playlist in playlists:
        visible_ids = [m.id for m in playlist.collection_titles]
        if not visible_ids:
            continue
        result.append(
            {
                "id": f"collection:pl-{playlist.hash}",
                "title": f"Collection: {playlist.name}",
                "movie_ids": visible_ids,
            }
        )
    return result


def collection_shelves(user, hidden_mode=False):
    """Hydrate overlapping collections together, preserving editorial order."""
    available = collections(hidden_mode)
    ids = {pk for group in available for pk in group["movie_ids"]}
    if not ids:
        return []
    movies = _visible_movies(hidden_mode).prefetch_related("genre", "tag").in_bulk(ids)
    ctx = _serializer_ctx(user)
    shelves = []
    for group in available:
        items = [
            _serialize(ctx, movies[pk], reason=group["title"], reason_tag="collection")
            for pk in group["movie_ids"] if pk in movies
        ]
        if items:
            shelves.append({
                "id": group["id"], "title": group["title"], "items": items,
                "total": len(items), "see_all": f"/browse/{group['id']}",
            })
    return shelves


def _collection_items(user, hidden_mode, movie_ids, title):
    order = {movie_id: index for index, movie_id in enumerate(movie_ids)}
    movies = sorted(
        _visible_movies(hidden_mode)
        .filter(id__in=movie_ids)
        .prefetch_related("genre", "tag"),
        key=lambda m: order.get(m.id, len(order)),
    )
    ctx = _serializer_ctx(user)
    return [
        _serialize(ctx, movie, reason=title, reason_tag="collection")
        for movie in movies
    ]


# --------------------------------------------------------------------------
# Rails
# --------------------------------------------------------------------------

def rail_payload(user, hidden_mode=False, rail_id="", limit=None, today=None,
                 collections_cache=None):
    """
    Full (uncut unless limit given) payload for a rail id:
    {"id", "title", "items", "total"} or None for unknown/empty rails.
    """
    if rail_id == "hidden_gems":
        items = hidden_gems(user, hidden_mode, limit=None)
        payload = {"id": rail_id, "title": "Hidden gems", "items": items}
    elif rail_id == "vault":
        items = vault(user, hidden_mode, limit=None, today=today)
        payload = {"id": rail_id, "title": "From the vault", "items": items}
    elif rail_id == "genre_roulette":
        roulette = genre_roulette(user, hidden_mode, limit=None, today=today)
        if not roulette:
            return None
        payload = {
            "id": rail_id,
            "title": roulette["title"],
            "items": roulette["items"],
        }
    elif rail_id.startswith("collection:"):
        if collections_cache is None:
            collections_cache = collections(hidden_mode)
        match = next(
            (c for c in collections_cache if c["id"] == rail_id), None
        )
        if match is None:
            return None
        payload = {
            "id": rail_id,
            "title": match["title"],
            "items": _collection_items(
                user, hidden_mode, match["movie_ids"], match["title"]
            ),
        }
    else:
        return None

    payload["total"] = len(payload["items"])
    if limit is not None:
        payload["items"] = payload["items"][:limit]
    return payload


def extra_rails(user, hidden_mode=False, limit=10, today=None,
                max_rails=MAX_EXTRA_RAILS_PER_DAY, rotation_slot=None) -> list:
    """
    Contract shape for home extra_rails: at most ``max_rails`` per day,
    ordered deterministically by SHA1(user.id:date:rail_id). Items already
    impressed in the last 7 days are dropped unless that would leave the
    rail with fewer than 4 items.
    """
    day = _today(today)
    if rotation_slot is None:
        local_now = timezone.localtime()
        rotation_slot = int(local_now.timestamp() // (60 * 60 * 6))
    all_collections = collections(hidden_mode)

    def by_day(ids):
        return sorted(ids, key=lambda rid: _rail_sort_key(user.id, day, rid))

    smart_queue = by_day(SMART_RAIL_IDS)
    collection_queue = by_day([c["id"] for c in all_collections])

    # Interleave the two queues so the lineup mixes curated discovery with
    # franchises; which type leads varies per user and day.
    ordered_ids = []
    collections_taken = 0
    smart_first = _rail_sort_key(user.id, day, "lineup") < "8"
    queues = (
        [smart_queue, collection_queue] if smart_first
        else [collection_queue, smart_queue]
    )
    while smart_queue or collection_queue:
        for queue in queues:
            if not queue:
                continue
            if queue is collection_queue:
                if collections_taken >= MAX_COLLECTION_RAILS_PER_DAY:
                    collection_queue.clear()
                    continue
                collections_taken += 1
            ordered_ids.append(queue.pop(0))

    impressed = impressed_hashes(user, today=day)
    rails = []
    for rail_id in ordered_ids:
        if len(rails) >= max_rails:
            break
        payload = rail_payload(
            user,
            hidden_mode,
            rail_id,
            today=day,
            collections_cache=all_collections,
        )
        if not payload or not payload["items"]:
            continue
        items = payload["items"]
        if impressed:
            fresh = [
                item for item in items if item.get("hash") not in impressed
            ]
            if len(fresh) >= MIN_RAIL_ITEMS_AFTER_IMPRESSION_FILTER:
                items = fresh
        items = _rotate_items(items, user.id, rotation_slot, rail_id)
        rails.append(
            {
                "id": payload["id"],
                "title": payload["title"],
                "items": items[:limit],
                "see_all": f"/browse/{payload['id']}",
                "total": payload["total"],
            }
        )
    return rails
