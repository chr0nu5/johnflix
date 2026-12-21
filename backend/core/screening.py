"""Small, scoped projections of the catalogue for Lume."""
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, OuterRef, Prefetch, Q, Subquery, Window
from django.db.models.functions import RowNumber
from django.http import Http404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from shared.media import media_url
from .models import Content, Episode, Genre, Media, Movie, Progress, Tag, ViewingPreference, WatchList
from .views import invalidate_user_personalized_cache, serialize_home_movie
from .visibility import filter_visible, get_visible_or_404


def _art(field):
    return media_url(field.url) if field else None


def _titles(model, request):
    return filter_visible(model.objects.all(), request).prefetch_related(
        Prefetch("genre", filter_visible(Genre.objects.all(), request)),
        Prefetch("tag", filter_visible(Tag.objects.all(), request)),
    )


def _shows(request):
    start = filter_visible(Episode.objects.all(), request).filter(
        season__media=OuterRef("pk"), media__gt=""
    ).order_by("season__number", "number", "pk")
    return _titles(Media, request).select_related("content").annotate(
        pilot=Subquery(start.values("pk")[:1])
    )


def _show_cards(shows, request):
    episodes = Episode.objects.in_bulk([s.pilot for s in shows if s.pilot])
    saved = set(WatchList.objects.filter(user=request.user, media__in=shows).values_list("media_id", flat=True))
    cards = []
    for show in shows:
        first = episodes.get(show.pilot)
        cards.append({
            "hash": show.hash, "type": "media", "title": show.name, "library": show.content.name,
            "date": show.date or show.first_air_date, "description": show.description, "tagline": show.tagline,
            "genre": [{"hash": g.hash, "name": g.name} for g in show.genre.all()[:4]],
            "cover": _art(show.cover), "backdrop": _art(show.backdrop or (first and first.cover)),
            "tmdb_rating": show.tmdb_rating, "is_watchlist": show.pk in saved,
            "preview_episode": {
                "hash": first.hash, "duration": first.duration, "media": _art(first.media), "height": first.height
            } if first else None,
        })
    return cards


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def libraries(request):
    """A bounded selection per library. A correlated subquery finds playable pilots."""
    sections = filter_visible(Content.objects.all(), request).order_by("name")
    key = request.query_params.get("library")
    if key:
        sections = sections.filter(hash=key)
    groups = {c.pk: {"name": c.name, "hash": c.hash, "cover": _art(c.cover), "items": [], "count": 0}
              for c in sections}
    if key and not groups:
        raise Http404
    shows = list(_shows(request).filter(content_id__in=groups).annotate(
        total=Window(Count("pk"), partition_by=F("content_id")),
        rank=Window(RowNumber(), partition_by=F("content_id"), order_by=[
            F("tmdb_votes").desc(nulls_last=True), F("created_date").desc(), F("pk").desc()
        ])
    ).filter(rank__lte=18 if key else 7).order_by("content_id", "rank"))
    for show, card in zip(shows, _show_cards(shows, request)):
        groups[show.content_id]["items"].append(card)
        groups[show.content_id]["count"] = show.total
    for group in groups.values():
        # Give a wide, HD opening scene priority in the marquee, retaining
        # the catalogue ranking within each tier and the full listing below.
        group["items"].sort(key=lambda item: (
            bool(item["preview_episode"]),
            (item["preview_episode"] or {}).get("height", 0) >= 720,
            bool(item["backdrop"]),
        ), reverse=True)
    return Response({"libraries": list(groups.values())})


def _find(request, key):
    film = _titles(Movie, request).filter(hash=key).first()
    if film:
        return film
    return get_visible_or_404(Episode.objects.select_related("season__media__content"), request, hash=key)


def _episode_card(episode, saved):
    show = episode.season.media
    return {
        "hash": episode.hash, "type": "episode", "title": episode.title,
        "series": show.name, "series_hash": show.hash, "season": episode.season.number, "number": episode.number,
        "description": episode.description or show.description, "tmdb_rating": show.tmdb_rating,
        "cover": _art(episode.cover or show.cover), "backdrop": _art(show.backdrop or episode.cover),
        "duration": episode.duration, "date": episode.date, "video": _art(episode.media),
        "is_watchlist": saved,
    }


def _vote(row):
    return {"favorite": bool(row and row.favorite), "rating": row.rating if row else 0}


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def screening(request, hash):
    title = _find(request, hash)
    film = isinstance(title, Movie)
    target = {"user": request.user, "movie" if film else "episode": title}
    if request.method == "POST":
        data = request.data
        if not isinstance(data, dict) or not any(k in data for k in ("rating", "favorite")):
            return Response({"detail": "Missing preference"}, status=400)
        if ("favorite" in data and type(data["favorite"]) is not bool) or (
            "rating" in data and (type(data["rating"]) is not int or data["rating"] not in (-1, 0, 1))
        ):
            return Response({"detail": "Invalid preference"}, status=400)
        changes = {k: data[k] for k in ("favorite", "rating") if k in data}
        with transaction.atomic():
            row, _ = ViewingPreference.objects.update_or_create(**target, defaults=changes)
        invalidate_user_personalized_cache(request.user.pk)
        return Response(_vote(row))

    row = ViewingPreference.objects.filter(**target).first()
    progress = Progress.objects.filter(**target).order_by("-modified_date").first()
    saved = WatchList.objects.filter(**target).exists()
    if film:
        item = serialize_home_movie(title)
        item.update(type="movie", is_watchlist=saved)
    else:
        item = _episode_card(title, saved)
        item["genre"] = list(filter_visible(title.season.media.genre.all(), request).values("hash", "name")[:4])
    item.update(_vote(row), storyboard=media_url(title.storyboard) or None,
                height=title.height or None, has_subtitle=bool(title.subtitle_id),
                progress={"time": progress.time or 0, "duration": title.duration} if progress else None)
    return Response(item)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def favorites(request):
    rows = ViewingPreference.objects.filter(user=request.user, favorite=True).filter(
        Q(movie__in=filter_visible(Movie.objects.all(), request))
        | Q(episode__in=filter_visible(Episode.objects.all(), request))
    ).select_related("episode__season__media").order_by("-modified", "-pk")
    page = Paginator(rows, 24).get_page(request.query_params.get("page", 1))
    entries = list(page)
    films = _titles(Movie, request).in_bulk([r.movie_id for r in entries if r.movie_id])
    saved = WatchList.objects.filter(user=request.user).filter(
        Q(movie_id__in=films) | Q(episode_id__in=[r.episode_id for r in entries if r.episode_id])
    )
    movie_ids, episode_ids = set(), set()
    for s in saved:
        movie_ids.add(s.movie_id)
        episode_ids.add(s.episode_id)
    items = []
    for r in entries:
        if r.movie_id in films:
            item = serialize_home_movie(films[r.movie_id])
            item.update(type="movie", is_watchlist=r.movie_id in movie_ids)
            items.append(item)
        elif r.episode:
            items.append(_episode_card(r.episode, r.episode_id in episode_ids))
    return Response({"count": page.paginator.count, "page": page.number, "has_next": page.has_next(), "results": items})


def _nearby(queryset, genres, tags, base):
    """Limit the candidate pool in SQL, then score exact overlaps in Python."""
    matches = Q(genre__in=genres) | Q(tag__in=tags)
    if base.date:
        matches |= Q(date__year__range=(base.date.year - 2, base.date.year + 2))
    if base.original_language:
        matches |= Q(original_language=base.original_language)
    if isinstance(base, Media) and queryset.model is Media:
        matches |= Q(content=base.content)
    if queryset.model is type(base):
        queryset = queryset.exclude(pk=base.pk)
    return queryset.filter(matches).annotate(
        shared_credits=Count("tag", filter=Q(tag__in=tags), distinct=True),
        shared_genres=Count("genre", filter=Q(genre__in=genres), distinct=True),
    ).order_by("-shared_credits", "-shared_genres", F("tmdb_votes").desc(nulls_last=True), "pk")[:36]


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def network(request):
    key = request.query_params.get("hash")
    movies = _titles(Movie, request).filter(media__gt="")
    shows = _shows(request)
    base = None
    if key:
        base = movies.filter(hash=key).first() or shows.filter(hash=key).first()
        if not base:
            episode = get_visible_or_404(Episode, request, hash=key)
            base = get_visible_or_404(shows, request, pk=episode.season.media_id)
    else:
        base = movies.order_by(F("tmdb_votes").desc(nulls_last=True), "pk").first() or shows.first()
    if not base:
        return Response({"center": None, "neighbors": []})
    genres = {g.pk: g.name for g in base.genre.all()}
    tags = {t.pk: t.name for t in base.tag.all()}
    film_pool = list(_nearby(movies, list(genres), list(tags), base))
    show_pool = list(_nearby(shows, list(genres), list(tags), base))
    pool = film_pool + show_pool
    if len(pool) < 8:
        pool += list(movies.exclude(pk__in=[f.pk for f in film_pool]
                                    + ([base.pk] if isinstance(base, Movie) else [])).order_by("-date", "pk")[:8])
    prefs = {p.movie_id: p for p in ViewingPreference.objects.filter(
        user=request.user, movie_id__in=[f.pk for f in pool if isinstance(f, Movie)]
    )}
    lens = request.query_params.get("lens")
    scores = {}
    for obj in pool:
        shared = [genres[g.pk] for g in obj.genre.all() if g.pk in genres]
        people = [tags[t.pk] for t in obj.tag.all() if t.pk in tags]
        if lens == "credit" and not people:
            continue
        if lens == "genre" and not shared:
            continue
        if lens == "period" and not (base.date and obj.date and abs(base.date.year - obj.date.year) <= 3):
            continue
        if lens == "contrast" and (not people or shared):
            continue
        affinity = len(shared) * 4 + min(4, len(people)) * 6
        reasons = people[:1] + shared[:2]
        if base.date and obj.date and abs(base.date.year - obj.date.year) <= 2:
            affinity += 2
            reasons.append(str(obj.date.year))
        if base.original_language and base.original_language == obj.original_language:
            affinity += 1
            reasons.append(base.original_language.upper())
        if isinstance(obj, Media) and isinstance(base, Media) and base.content_id == obj.content_id:
            affinity += 2
            reasons.append(obj.content.name)
        pref = prefs.get(obj.pk) if isinstance(obj, Movie) else None
        if pref:
            affinity += pref.rating * 5 + int(pref.favorite) * 2
        scores[obj] = (affinity, reasons[:3])

    # Several files can represent a single release (different cuts or encodes).
    # Keep the highest-ranked copy without merging or changing the underlying records.
    def identity(obj):
        title = obj.title if isinstance(obj, Movie) else obj.name
        return type(obj), title.strip().casefold(), obj.date.year if obj.date else None

    ranked = []
    seen = {identity(base)}
    for obj in sorted(scores, key=lambda obj: (scores[obj][0], obj.tmdb_rating or 0), reverse=True):
        key = identity(obj)
        if key not in seen:
            seen.add(key)
            ranked.append(obj)
            if len(ranked) == 8:
                break
    all_nodes = [base, *ranked]
    saved = set(WatchList.objects.filter(user=request.user, movie__in=[
        obj for obj in all_nodes if isinstance(obj, Movie)
    ]).values_list("movie__hash", flat=True))
    series_cards = iter(_show_cards([obj for obj in all_nodes if isinstance(obj, Media)], request))
    cards = []
    for obj in all_nodes:
        if isinstance(obj, Media):
            item = next(series_cards)
        else:
            item = serialize_home_movie(obj, watchlist_hashes=saved)
            item["type"] = "movie"
        if obj != base:
            item["affinity"], item["connections"] = scores[obj]
        cards.append(item)
    return Response({"center": cards[0], "neighbors": cards[1:]})
