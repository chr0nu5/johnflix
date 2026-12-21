"""
Search v2 - Postgres full-text + trigram search with a portable fallback.

Postgres path (requires core/migrations/0019_search_infra):
  * ranked match on the ``search_doc`` tsvector columns kept fresh by
    triggers (``ts_rank`` + ``websearch_to_tsquery('simple', unaccent(q))``),
    boosted by the same exact/prefix/contains scores the legacy view used;
  * when the tsquery finds nothing, a trigram pass over the title columns
    (``word_similarity(query, title) > 0.3``) catches typos. word_similarity
    is used instead of plain similarity() because similarity() compares the
    whole title string, which drops below the 0.3 threshold for one-letter
    typos against long titles.

Any other vendor (sqlite test suite) or a Postgres error falls back to a
pure-Python port of the legacy ``unified_search_view`` behaviour
(icontains + in-memory scoring), so the response shape is identical
everywhere.

Visibility is enforced exclusively through ``core.visibility.visibility_q``
(exclusive hidden-mode semantics, parental chain included). Note this is
deliberately stricter than the legacy view in hidden mode: hidden mode now
returns *effectively* hidden rows (own flag OR hidden ancestor) instead of
own-flag-only.

The URL wiring for ``search_view_v2`` / ``search_suggest_view`` belongs to a
later wave - this module must not import or edit ``core.urls``/``core.views``.
"""

import logging

from django.core.paginator import Paginator
from django.db import DatabaseError, connection
from django.db.models import BooleanField, Count, FloatField, Q
from django.db.models.expressions import RawSQL
from django.http import QueryDict
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.models import Content, Episode, Genre, Media, Movie, Tag, WatchList
from core.visibility import resolve_hidden_mode, visibility_q
from shared.media import media_url

logger = logging.getLogger(__name__)

MAX_PER_BUCKET = 300
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
SUGGEST_LIMIT = 8
ALL_TYPES = ("movie", "episode", "media", "content")

# ts_rank returns ~0.03-0.6; scale it so it breaks ties between the legacy
# integer boosts (240/170/110) without ever outranking an exact-title match.
RANK_WEIGHT = 100.0
TRGM_THRESHOLD = 0.3

_FTS_QUERY = "websearch_to_tsquery('simple', unaccent(%s))"

# (column reference, rank weight) per bucket. The parental joins referenced
# here always exist because visibility_q() filters through the same chain.
_FTS_DOCS = {
    "movie": (('"core_movie"."search_doc"', 1.0),),
    "episode": (
        ('"core_episode"."search_doc"', 1.0),
        ('"core_media"."search_doc"', 0.5),
        ('"core_content"."search_doc"', 0.34),
    ),
    "media": (
        ('"core_media"."search_doc"', 1.0),
        ('"core_content"."search_doc"', 0.34),
    ),
    "content": (('"core_content"."search_doc"', 1.0),),
}

_TRGM_COLS = {
    "movie": '"core_movie"."title"',
    "episode": '"core_episode"."title"',
    "media": '"core_media"."name"',
    "content": '"core_content"."name"',
}


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------

def _is_postgres():
    return connection.vendor == "postgresql"


def _file_url(field):
    """Absolute CDN URL or None (legacy view returned None for empty)."""
    return media_url(field) or None


def _score_text(value, query):
    """Legacy relevance scoring: exact 240 / prefix 170 / contains 110."""
    if not query:
        return 0
    text = (value or "").lower()
    q = query.lower()
    if not text:
        return 0
    if text == q:
        return 240
    if text.startswith(q):
        return 170
    if q in text:
        return 110
    return 0


def _normalize_types(content_types):
    """Accept CSV string or iterable; unknown values are ignored."""
    if not content_types:
        return list(ALL_TYPES)
    if isinstance(content_types, str):
        content_types = content_types.split(",")
    wanted = {str(t).strip().lower() for t in content_types}
    picked = [t for t in ALL_TYPES if t in wanted]
    return picked or list(ALL_TYPES)


def _iso(value):
    return value.isoformat() if value else None


# ---------------------------------------------------------------------------
# Base querysets (visibility + genre/tag filters, shared by both engines)
# ---------------------------------------------------------------------------

def _movie_qs(hidden_mode, genres, tags):
    qs = Movie.objects.filter(visibility_q(Movie, hidden_mode)).prefetch_related("genre", "tag")
    if genres:
        qs = qs.filter(genre__hash__in=genres)
    if tags:
        qs = qs.filter(tag__hash__in=tags)
    return qs


def _episode_qs(hidden_mode, genres, tags):
    qs = Episode.objects.filter(visibility_q(Episode, hidden_mode)).select_related(
        "season__media__content"
    ).prefetch_related("tag", "season__media__genre", "season__media__tag")
    if genres:
        qs = qs.filter(season__media__genre__hash__in=genres)
    if tags:
        qs = qs.filter(Q(tag__hash__in=tags) | Q(season__media__tag__hash__in=tags))
    return qs


def _media_qs(hidden_mode, genres, tags):
    qs = Media.objects.filter(visibility_q(Media, hidden_mode)).select_related(
        "content"
    ).prefetch_related("genre", "tag")
    # Season count in one query (the legacy view did an N+1 count per media,
    # own-flag semantics kept: hidden mode counts hidden-flagged seasons).
    qs = qs.annotate(
        _seasons=Count("season", distinct=True, filter=Q(season__hidden=bool(hidden_mode)))
    )
    if genres:
        qs = qs.filter(genre__hash__in=genres)
    if tags:
        qs = qs.filter(tag__hash__in=tags)
    return qs


def _content_qs(hidden_mode, genres, tags):
    qs = Content.objects.filter(visibility_q(Content, hidden_mode))
    if genres:
        qs = qs.filter(media__genre__hash__in=genres)
    if tags:
        qs = qs.filter(media__tag__hash__in=tags)
    return qs


_BASE_QS = {
    "movie": _movie_qs,
    "episode": _episode_qs,
    "media": _media_qs,
    "content": _content_qs,
}


# ---------------------------------------------------------------------------
# Item builders - EXACT legacy /search/ shapes per bucket
# ---------------------------------------------------------------------------

def _movie_item(movie, watchlist_movie_hashes):
    return {
        "hash": movie.hash,
        "title": movie.title,
        "description": movie.description,
        "cover": _file_url(movie.cover),
        "backdrop": _file_url(movie.backdrop),
        "date": _iso(movie.date),
        "year": movie.date.year if movie.date else None,
        "type": "movie",
        "duration": movie.duration,
        "views": movie.views,
        "created_date": _iso(movie.created_date),
        "is_watchlist": movie.hash in watchlist_movie_hashes,
        "url": f"/player/{movie.hash}",
    }


def _episode_item(episode, watchlist_episode_hashes):
    media = episode.season.media if episode.season else None
    content = media.content if media else None
    return {
        "hash": episode.hash,
        "title": episode.title,
        "description": episode.description,
        "cover": _file_url(episode.cover) or _file_url(media.cover if media else None),
        "backdrop": _file_url(media.backdrop if media else None),
        "date": _iso(episode.date),
        "year": episode.date.year if episode.date else None,
        "type": "episode",
        "duration": episode.duration,
        "views": episode.views,
        "season": episode.season.number if episode.season else None,
        "episode": episode.number,
        "media_hash": media.hash if media else None,
        "media_name": media.name if media else None,
        "content_hash": content.hash if content else None,
        "content_name": content.name if content else None,
        "created_date": _iso(episode.created_date),
        "is_watchlist": episode.hash in watchlist_episode_hashes,
        "url": f"/player/{episode.hash}",
    }


def _media_item(media):
    return {
        "hash": media.hash,
        "title": media.name,
        "description": media.description,
        "cover": _file_url(media.cover),
        "backdrop": _file_url(media.backdrop),
        "date": _iso(media.date),
        "year": media.date.year if media.date else None,
        "type": "media",
        "seasons": getattr(media, "_seasons", 0),
        "views": 0,
        "content_hash": media.content.hash if media.content else None,
        "content_name": media.content.name if media.content else None,
        "created_date": _iso(media.created_date),
        "is_watchlist": False,
        "url": f"/media/{media.hash}",
    }


def _content_item(content):
    return {
        "hash": content.hash,
        "title": content.name,
        "description": None,
        "cover": _file_url(content.cover),
        "backdrop": None,
        "date": None,
        "year": None,
        "type": "content",
        "duration": None,
        "views": 0,
        "created_date": _iso(content.created_date),
        "is_watchlist": False,
        "url": f"/content/{content.hash}",
    }


def _movie_relevance(movie, query):
    return _score_text(movie.title, query) + _score_text(movie.description, query) // 2


def _episode_relevance(episode, query):
    media = episode.season.media if episode.season else None
    content = media.content if media else None
    relevance = _score_text(episode.title, query)
    relevance += _score_text(episode.description, query) // 2
    if media:
        relevance += _score_text(media.name, query) // 2
    if content:
        relevance += _score_text(content.name, query) // 3
    return relevance


def _media_relevance(media, query):
    relevance = _score_text(media.name, query)
    relevance += _score_text(media.description, query) // 2
    relevance += _score_text(media.content.name if media.content else "", query) // 3
    return relevance


def _content_relevance(content, query):
    return _score_text(content.name, query)


def _build_item(bucket, obj, wl_movies, wl_episodes):
    if bucket == "movie":
        return _movie_item(obj, wl_movies), _movie_relevance
    if bucket == "episode":
        return _episode_item(obj, wl_episodes), _episode_relevance
    if bucket == "media":
        return _media_item(obj), _media_relevance
    return _content_item(obj), _content_relevance


# ---------------------------------------------------------------------------
# Fallback engine: pure-Python port of the legacy icontains behaviour
# ---------------------------------------------------------------------------

_ICONTAINS_FILTERS = {
    "movie": lambda q: Q(title__icontains=q) | Q(description__icontains=q),
    "episode": lambda q: (
        Q(title__icontains=q)
        | Q(description__icontains=q)
        | Q(season__media__name__icontains=q)
        | Q(season__media__content__name__icontains=q)
    ),
    "media": lambda q: (
        Q(name__icontains=q)
        | Q(description__icontains=q)
        | Q(content__name__icontains=q)
    ),
    "content": lambda q: Q(name__icontains=q),
}


def _collect_fallback(query, genres, tags, types, hidden_mode, wl_movies, wl_episodes):
    results = []
    for bucket in types:
        qs = _BASE_QS[bucket](hidden_mode, genres, tags)
        if query:
            qs = qs.filter(_ICONTAINS_FILTERS[bucket](query))
        for obj in qs.distinct()[:MAX_PER_BUCKET]:
            item, relevance_fn = _build_item(bucket, obj, wl_movies, wl_episodes)
            item["_relevance"] = relevance_fn(obj, query)
            results.append(item)
    return results


# ---------------------------------------------------------------------------
# Postgres engine: tsvector rank + trigram typo fallback
# ---------------------------------------------------------------------------

def _pg_predicates(bucket, query, mode):
    """Return (match RawSQL, rank RawSQL) for the given engine mode."""
    if mode == "trgm":
        col = _TRGM_COLS[bucket]
        match = RawSQL(
            f"word_similarity(%s, {col}) > {TRGM_THRESHOLD}",
            (query,),
            output_field=BooleanField(),
        )
        rank = RawSQL(
            f"coalesce(word_similarity(%s, {col}), 0)",
            (query,),
            output_field=FloatField(),
        )
        return match, rank

    docs = _FTS_DOCS[bucket]
    match_sql = " OR ".join(f"{col} @@ {_FTS_QUERY}" for col, _ in docs)
    rank_sql = " + ".join(
        f"coalesce(ts_rank({col}, {_FTS_QUERY}), 0) * {weight}" for col, weight in docs
    )
    params = tuple(query for _ in docs)
    match = RawSQL(match_sql, params, output_field=BooleanField())
    rank = RawSQL(rank_sql, params, output_field=FloatField())
    return match, rank


def _collect_postgres(query, genres, tags, types, hidden_mode, wl_movies, wl_episodes):
    """Ranked SQL search; trigram pass only when FTS finds nothing at all."""
    for mode in ("fts", "trgm"):
        results = []
        for bucket in types:
            qs = _BASE_QS[bucket](hidden_mode, genres, tags)
            match, rank = _pg_predicates(bucket, query, mode)
            qs = (
                qs.annotate(_match=match, _rank=rank)
                .filter(_match=True)
                .distinct()
                .order_by("-_rank", "-created_date")
            )
            for obj in qs[:MAX_PER_BUCKET]:
                item, relevance_fn = _build_item(bucket, obj, wl_movies, wl_episodes)
                item["_relevance"] = relevance_fn(obj, query) + float(obj._rank or 0) * RANK_WEIGHT
                results.append(item)
        if results:
            return results
    return []


# ---------------------------------------------------------------------------
# Ordering / pagination (legacy-identical)
# ---------------------------------------------------------------------------

def _sort_results(results, ordering):
    if ordering == "relevance":
        results.sort(
            key=lambda x: (x.get("_relevance", 0), x.get("created_date") or ""),
            reverse=True,
        )
        return
    reverse = ordering.startswith("-")
    field = ordering[1:] if reverse else ordering
    if field == "title":
        results.sort(key=lambda x: (x.get("title") or "").lower(), reverse=reverse)
    elif field == "date":
        results.sort(key=lambda x: x.get("date") or "", reverse=reverse)
    elif field == "views":
        results.sort(key=lambda x: x.get("views") or 0, reverse=reverse)
    elif field == "duration":
        results.sort(key=lambda x: x.get("duration") or 0, reverse=reverse)
    else:
        results.sort(key=lambda x: x.get("created_date") or "", reverse=reverse)


def _as_querydict(base_params):
    if hasattr(base_params, "urlencode"):
        return base_params.copy()
    params = QueryDict(mutable=True)
    for key, value in (base_params or {}).items():
        params[key] = value
    return params


def _page_url(base_params, page, page_size):
    params = _as_querydict(base_params)
    params["page"] = page
    params["page_size"] = page_size
    return f"/search/?{params.urlencode()}"


def _default_base_params(query, genres, tags, ordering, hidden_mode):
    params = QueryDict(mutable=True)
    if query:
        params["search"] = query
    if genres:
        params["genre"] = ",".join(genres)
    if tags:
        params["tag"] = ",".join(tags)
    params["ordering"] = ordering
    if hidden_mode:
        params["hidden"] = "true"
    return params


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def search_catalog(query="", genres=None, tags=None, ordering=None, content_types=None,
                   hidden_mode=False, page=1, page_size=DEFAULT_PAGE_SIZE, user=None,
                   base_params=None):
    """
    Unified catalog search. Returns the exact legacy GET /search/ payload:

        {"results": [...], "count", "page", "page_size", "total_pages",
         "has_next", "has_previous", "next", "previous"}

    ``hidden_mode`` must already be resolved by the caller
    (``core.visibility.resolve_hidden_mode``); this function trusts it.
    """
    query = (query or "").strip()
    genres = [g.strip() for g in (genres or []) if g and str(g).strip()]
    tags = [t.strip() for t in (tags or []) if t and str(t).strip()]
    hidden_mode = bool(hidden_mode)
    types = _normalize_types(content_types)
    ordering = (ordering or "").strip() or ("relevance" if query else "-created_date")

    try:
        page = max(int(page), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(page_size)
    except (TypeError, ValueError):
        page_size = DEFAULT_PAGE_SIZE
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))

    wl_movies, wl_episodes = set(), set()
    if user is not None and getattr(user, "is_authenticated", False):
        wl_movies = set(
            WatchList.objects.filter(user=user, movie__isnull=False)
            .values_list("movie__hash", flat=True)
        )
        wl_episodes = set(
            WatchList.objects.filter(user=user, episode__isnull=False)
            .values_list("episode__hash", flat=True)
        )

    results = None
    if query and _is_postgres():
        try:
            results = _collect_postgres(
                query, genres, tags, types, hidden_mode, wl_movies, wl_episodes
            )
        except DatabaseError:
            # Migration 0019 not applied / SQL error: degrade to the portable
            # path instead of 500ing the search box.
            logger.exception("search v2: postgres path failed, using fallback")
            results = None
    if results is None:
        results = _collect_fallback(
            query, genres, tags, types, hidden_mode, wl_movies, wl_episodes
        )

    _sort_results(results, ordering)

    paginator = Paginator(results, page_size)
    page_obj = paginator.get_page(page)

    if base_params is None:
        base_params = _default_base_params(query, genres, tags, ordering, hidden_mode)

    payload = list(page_obj)
    for item in payload:
        item.pop("_relevance", None)

    return {
        "results": payload,
        "count": paginator.count,
        "page": page,
        "page_size": page_size,
        "total_pages": paginator.num_pages,
        "has_next": page_obj.has_next(),
        "has_previous": page_obj.has_previous(),
        "next": (
            _page_url(base_params, page_obj.next_page_number(), page_size)
            if page_obj.has_next() else None
        ),
        "previous": (
            _page_url(base_params, page_obj.previous_page_number(), page_size)
            if page_obj.has_previous() else None
        ),
    }


# ---------------------------------------------------------------------------
# Suggest (command palette) - values() only, no serializers, no N+1
# ---------------------------------------------------------------------------

def _suggest_narrow(qs, field, query, mode):
    if mode == "prefix":
        return qs.filter(**{f"{field}__istartswith": query})
    return qs.filter(**{f"{field}__icontains": query}).exclude(
        **{f"{field}__istartswith": query}
    )


def _suggest_movies(query, hidden_mode, mode, limit):
    qs = _suggest_narrow(
        Movie.objects.filter(visibility_q(Movie, hidden_mode)), "title", query, mode
    )
    rows = qs.order_by("-views", "-created_date").values("hash", "title", "cover", "date")[:limit]
    out = []
    for row in rows:
        year = row["date"].year if row["date"] else None
        out.append({
            "type": "movie",
            "hash": row["hash"],
            "title": row["title"],
            "subtitle": f"{year} · Movie" if year else "Movie",
            "cover": _file_url(row["cover"]),
            "url": f"/player/{row['hash']}",
        })
    return out


def _suggest_media(query, hidden_mode, mode, limit):
    qs = _suggest_narrow(
        Media.objects.filter(visibility_q(Media, hidden_mode)), "name", query, mode
    )
    rows = qs.order_by("-created_date").values("hash", "name", "cover", "date")[:limit]
    out = []
    for row in rows:
        year = row["date"].year if row["date"] else None
        out.append({
            "type": "media",
            "hash": row["hash"],
            "title": row["name"],
            "subtitle": f"{year} · Show" if year else "Show",
            "cover": _file_url(row["cover"]),
            "url": f"/media/{row['hash']}",
        })
    return out


def _suggest_episodes(query, hidden_mode, mode, limit):
    qs = _suggest_narrow(
        Episode.objects.filter(visibility_q(Episode, hidden_mode)), "title", query, mode
    )
    rows = qs.order_by("-views", "-created_date").values(
        "hash", "title", "cover", "number",
        "season__number", "season__media__name", "season__media__cover",
    )[:limit]
    out = []
    for row in rows:
        marker = None
        if row["season__number"] is not None and row["number"] is not None:
            marker = f"S{row['season__number']}E{row['number']}"
        elif row["number"] is not None:
            marker = f"E{row['number']}"
        subtitle = " · ".join(p for p in (marker, row["season__media__name"]) if p) or "Episode"
        out.append({
            "type": "episode",
            "hash": row["hash"],
            "title": row["title"],
            "subtitle": subtitle,
            "cover": _file_url(row["cover"]) or _file_url(row["season__media__cover"]),
            "url": f"/player/{row['hash']}",
        })
    return out


def _suggest_contents(query, hidden_mode, mode, limit):
    qs = _suggest_narrow(
        Content.objects.filter(visibility_q(Content, hidden_mode)), "name", query, mode
    )
    rows = qs.order_by("-created_date").values("hash", "name", "cover")[:limit]
    return [
        {
            "type": "content",
            "hash": row["hash"],
            "title": row["name"],
            "subtitle": "Category",
            "cover": _file_url(row["cover"]),
            "url": f"/content/{row['hash']}",
        }
        for row in rows
    ]


def _suggest_taxonomy(model, type_name, url_param):
    def fetch(query, hidden_mode, mode, limit):
        qs = _suggest_narrow(
            model.objects.filter(hidden=bool(hidden_mode)), "name", query, mode
        )
        rows = qs.order_by("order", "name").values("hash", "name", "cover")[:limit]
        return [
            {
                "type": type_name,
                "hash": row["hash"],
                "title": row["name"],
                "subtitle": type_name.capitalize(),
                "cover": _file_url(row["cover"]),
                "url": f"/search?{url_param}={row['hash']}",
            }
            for row in rows
        ]
    return fetch


_SUGGEST_SOURCES = (
    _suggest_movies,
    _suggest_media,
    _suggest_episodes,
    _suggest_contents,
    _suggest_taxonomy(Genre, "genre", "genre"),
    _suggest_taxonomy(Tag, "tag", "tag"),
)


def suggest(query, hidden_mode=False, user=None, limit=SUGGEST_LIMIT):
    """
    Command-palette suggestions across movies/media/episodes/contents/genres/
    tags. Prefix matches always outrank contains matches. Max 8 items.
    """
    query = (query or "").strip()
    if not query:
        return []
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = SUGGEST_LIMIT
    limit = max(1, min(limit, SUGGEST_LIMIT))
    hidden_mode = bool(hidden_mode)

    out = []
    seen = set()
    for mode in ("prefix", "contains"):
        for source in _SUGGEST_SOURCES:
            remaining = limit - len(out)
            if remaining <= 0:
                return out
            for row in source(query, hidden_mode, mode, remaining):
                key = (row["type"], row["hash"])
                if key in seen:
                    continue
                seen.add(key)
                out.append(row)
                if len(out) >= limit:
                    return out
    return out


# ---------------------------------------------------------------------------
# Ready-to-wire DRF views (urls.py wiring happens in a later wave)
# ---------------------------------------------------------------------------

@extend_schema(tags=["Search"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_view_v2(request):
    """Search v2: same contract as the legacy GET /search/."""
    params = request.query_params
    try:
        page = max(int(params.get("page", 1)), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(params.get("page_size", DEFAULT_PAGE_SIZE))
    except (TypeError, ValueError):
        page_size = DEFAULT_PAGE_SIZE

    payload = search_catalog(
        query=params.get("search", ""),
        genres=[g for g in params.get("genre", "").split(",") if g.strip()],
        tags=[t for t in params.get("tag", "").split(",") if t.strip()],
        ordering=params.get("ordering") or None,
        content_types=params.get("type") or None,
        hidden_mode=resolve_hidden_mode(request),
        page=page,
        page_size=page_size,
        user=request.user,
        base_params=params.copy(),
    )
    return Response(payload)


@extend_schema(tags=["Search"])
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search_suggest_view(request):
    """GET /search/suggest/?q=<text> -> {"suggestions": [...]} (max 8)."""
    query = request.query_params.get("q", "")
    return Response({
        "suggestions": suggest(
            query,
            hidden_mode=resolve_hidden_mode(request),
            user=request.user,
        )
    })
