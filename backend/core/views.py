import hashlib
import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, Exists, F, OuterRef, Prefetch, Q, Subquery, Sum, When
from django.http import Http404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from shared.cache import redis_cache
from shared.media import media_url

from .mixins import HiddenFilterMixin
from .models import (
    AISubtitleTrack,
    Content,
    Episode,
    Genre,
    Media,
    Movie,
    PhotoCollection,
    Playlist,
    Progress,
    Season,
    SubtitleRealtime,
    Tag,
    UserInteractionSignal,
    WatchList,
)
from .permissions import CanAccessHiddenContent
from .serializers import (
    ContentSerializer,
    EpisodeSerializer,
    GenreSerializer,
    MediaSerializer,
    MovieSerializer,
    PhotoCollectionListSerializer,
    PhotoCollectionSerializer,
    PlaylistSerializer,
    SeasonSerializer,
    TagSerializer,
)
from .serializers_user import ContentMenuSerializer, UserProfileSerializer
from .subtitle_ai import (
    build_track_payload_from_existing_subtitle,
    resolve_subtitle_for_language,
    validate_subtitle_language,
)
from .visibility import (
    assert_can_reference,
    filter_visible,
    get_visible_or_404,
    is_visible,
    resolve_hidden_mode,
)


logger = logging.getLogger(__name__)

HOME_FEED_USER_RESOURCE = "home:feed:v4"
HOME_FEED_GLOBAL_PLAYLISTS_RESOURCE = "home:playlists:v3"
HOME_ROTATION_SECONDS = 60 * 60 * 6


def serialize_audio_track(track):
    audio_url = None
    if track.audio:
        audio_url = media_url(track.audio.url)

    return {
        "id": track.id,
        "language": track.language,
        "label": track.label,
        "url": audio_url,
        "time_offset": track.time_offset or 0.0,
    }


def invalidate_user_personalized_cache(user_id: int):
    """Invalidate user-personalized cache resources affected by behavior changes."""
    redis_cache.invalidate_user(user_id, HOME_FEED_USER_RESOURCE)
    redis_cache.invalidate_user(user_id, "movies:recommended:v2")
    redis_cache.invalidate_user(user_id, "movies:dynamic-recent:v2")


def track_interaction_signal(
    *,
    user,
    signal_type: str,
    movie=None,
    media=None,
    episode=None,
    signal_value: float = 1.0,
    metadata: dict = None,
    dedupe_window_seconds: int = 120,
):
    """
    Store user interaction signals with light deduplication to avoid noisy writes.
    """
    metadata = metadata or {}
    filters = {
        "user": user,
        "signal_type": signal_type,
        "movie": movie,
        "media": media,
        "episode": episode,
    }

    threshold = timezone.now() - timedelta(seconds=dedupe_window_seconds)
    duplicate_exists = UserInteractionSignal.objects.filter(
        created_date__gte=threshold, **filters
    ).exists()

    if duplicate_exists:
        return None

    return UserInteractionSignal.objects.create(
        user=user,
        signal_type=signal_type,
        movie=movie,
        media=media,
        episode=episode,
        signal_value=signal_value,
        metadata=metadata,
    )


def build_user_movie_overlay(user, hidden_param: str = "false"):
    """
    Build per-user watchlist/progress maps once to overlay on cached/global payloads.
    """
    progress_qs = Progress.objects.filter(user=user, movie__isnull=False).select_related(
        "movie"
    )
    watchlist_qs = WatchList.objects.filter(user=user, movie__isnull=False).select_related(
        "movie"
    )

    if user.is_superuser and hidden_param == "true":
        progress_qs = progress_qs.filter(movie__hidden=True)
        watchlist_qs = watchlist_qs.filter(movie__hidden=True)
    else:
        progress_qs = progress_qs.filter(movie__hidden=False)
        watchlist_qs = watchlist_qs.filter(movie__hidden=False)

    watchlist_hashes = set(
        watchlist_qs.values_list("movie__hash", flat=True)
    )
    progress_map = {
        progress.movie.hash: {
            "time": progress.time,
            "duration": progress.movie.duration or 0,
        }
        for progress in progress_qs
        if progress.movie
    }
    return watchlist_hashes, progress_map


def serialize_home_movie(
    movie,
    *,
    watchlist_hashes=None,
    progress_map=None,
    reason=None,
    reason_tag=None,
    score=None,
):
    watchlist_hashes = watchlist_hashes or set()
    progress_map = progress_map or {}

    item = {
        "hash": movie.hash,
        "title": movie.title,
        "cover": media_url(movie.cover.url)
        if movie.cover
        else None,
        "backdrop": media_url(movie.backdrop.url)
        if getattr(movie, "backdrop", None)
        else None,
        "video": media_url(movie.media.url)
        if movie.media
        else None,
        "duration": movie.duration or 0,
        "date": movie.date or movie.created_date,
        "genre": [
            {"hash": genre.hash, "name": genre.name}
            for genre in movie.genre.all()[:4]
        ],
        "tag": [{"hash": tag.hash, "name": tag.name} for tag in movie.tag.all()[:8]],
        "description": movie.description,
        "tagline": getattr(movie, "tagline", None),
        "tmdb_rating": getattr(movie, "tmdb_rating", None),
        "tmdb_votes": getattr(movie, "tmdb_votes", None),
        "is_watchlist": movie.hash in watchlist_hashes,
        "progress": progress_map.get(movie.hash),
    }

    if reason:
        item["reason"] = reason
    if reason_tag:
        item["reason_tag"] = reason_tag
    if score is not None:
        item["score"] = round(float(score), 4)

    return item


def _home_rotation_slot(now=None):
    """Return the current six-hour slot used by stable home rotations."""
    moment = now or timezone.now()
    return int(moment.timestamp() // HOME_ROTATION_SECONDS)


def _rotate_home_items(items, *, user_id, rotation_slot, salt):
    """Cyclically rotate curated items while retaining their relative order."""
    values = list(items)
    if len(values) < 2:
        return values
    raw = f"{user_id}:{rotation_slot}:{salt}".encode("utf-8")
    offset = int(hashlib.sha256(raw).hexdigest(), 16) % len(values)
    return values[offset:] + values[:offset]


def _select_home_recommendations(items, *, limit, user_id, rotation_slot):
    """Keep relevance anchors and rotate a wider exploration pool."""
    values = list(items)
    if len(values) <= limit:
        return _rotate_home_items(
            values,
            user_id=user_id,
            rotation_slot=rotation_slot,
            salt="recommendations",
        )

    anchor_count = min(len(values), max(2, limit // 3))
    anchors = _rotate_home_items(
        values[:anchor_count],
        user_id=user_id,
        rotation_slot=rotation_slot,
        salt="recommendation-anchors",
    )
    exploration = sorted(
        values[anchor_count:],
        key=lambda item: hashlib.sha256(
            f"{user_id}:{rotation_slot}:explore:{item['hash']}".encode("utf-8")
        ).hexdigest(),
    )
    return (anchors + exploration)[:limit]


def _select_home_hero(recent, recommended, *, user_id, rotation_slot):
    """Cycle the hero through a balanced pool of fresh and relevant movies."""
    pool = []
    seen = set()
    for index in range(max(len(recent), len(recommended))):
        for source in (recent, recommended):
            if index >= len(source):
                continue
            item = source[index]
            has_artwork = item.get("backdrop") or item.get("cover")
            if item.get("hash") in seen or not has_artwork:
                continue
            seen.add(item["hash"])
            pool.append(item)
            if len(pool) >= 10:
                break
        if len(pool) >= 10:
            break
    if not pool:
        return None
    return pool[(int(user_id) + rotation_slot) % len(pool)]


def build_home_playlists_payload(hidden_param: str = "false"):
    """
    Build global playlists payload (user-agnostic). Per-user overlay is added later.
    """
    playlists = (
        Playlist.objects.filter(user=None, hidden=(hidden_param == "true"))
        .order_by("name")
        .prefetch_related(Prefetch(
            "movies",
            queryset=(Movie.objects.filter(hidden=hidden_param == "true")
                      .order_by("date", "created_date").prefetch_related("genre", "tag")[:20]),
            to_attr="feed_movies",
        ))
    )
    payload = []
    for playlist in playlists:
        movies = playlist.feed_movies
        movie_items = [
            {
                "hash": movie.hash,
                "title": movie.title,
                "cover": media_url(movie.cover.url)
                if movie.cover
                else None,
                "backdrop": media_url(movie.backdrop.url)
                if getattr(movie, "backdrop", None)
                else None,
                "video": media_url(movie.media.url)
                if movie.media
                else None,
                "duration": movie.duration or 0,
                "date": movie.date or movie.created_date,
                "genre": [
                    {"hash": genre.hash, "name": genre.name}
                    for genre in movie.genre.all()[:4]
                ],
                "tag": [{"hash": tag.hash, "name": tag.name} for tag in movie.tag.all()[:8]],
                "description": movie.description,
                "tagline": getattr(movie, "tagline", None),
                "tmdb_rating": getattr(movie, "tmdb_rating", None),
                "tmdb_votes": getattr(movie, "tmdb_votes", None),
            }
            for movie in movies
        ]
        payload.append(
            {
                "hash": playlist.hash,
                "name": playlist.name,
                "cover": media_url(playlist.cover.url)
                if playlist.cover
                else None,
                "movies": movie_items,
            }
        )

    return payload


def apply_hidden_filter(queryset, request):
    """
    Apply hidden filter to queryset based on user permissions.

    Thin wrapper kept for signature compatibility; delegates to
    core.visibility.filter_visible (the single enforcement path):
    - Superusers with ?hidden=true: see ONLY effectively-hidden content
      (own flag OR any ancestor's in the parental chain)
    - Everyone else: see ONLY fully-public content
    """
    return filter_visible(queryset, request)


def resolve_ordering(request, allowed, default):
    """
    Validate the ?ordering= query param against a per-resource whitelist.

    Every paginated listing accepts an ``ordering`` parameter; unknown or
    missing values fall back to that listing's default so responses stay
    deterministic and SQL-injection-free (only whitelisted field names ever
    reach ``order_by``).
    """
    ordering = request.query_params.get("ordering", "")
    if ordering in allowed:
        return ordering
    return default


def sort_serialized_results(results, ordering, field_map):
    """
    Order a list of already-serialized dicts by a whitelisted key.

    Used by listings that merge heterogeneous rows (watchlist, browse rails)
    where ordering cannot happen in SQL. ``field_map`` maps the public
    ordering value (e.g. ``-title``) to the dict key; ``None`` values sort
    last regardless of direction.
    """
    if not ordering or ordering not in field_map:
        return results
    key = field_map[ordering]
    reverse = ordering.startswith("-")

    def sort_key(item):
        value = item.get(key)
        missing = value is None or value == ""
        if isinstance(value, str):
            value = value.casefold()
        # Missing values always sink to the bottom for both directions.
        return (missing != reverse, value if not missing else "")

    return sorted(results, key=sort_key, reverse=reverse)


@extend_schema(tags=["Content"])
@extend_schema(
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content. Regular users will always see only public content (hidden=false).",
            required=False,
        ),
    ]
)
class ContentViewSet(HiddenFilterMixin, viewsets.ReadOnlyModelViewSet):
    """
    Content Categories API - Browse content organization categories.

    Content represents the main categories used to organize media (like TV Shows, Anime, etc).
    Each media item belongs to a content category.

    **How to use:**
    - GET /contents/ - List all content categories
    - GET /contents/{hash}/ - Get details of a specific content category

    **Example request:**
    ```bash
    curl http://localhost:8000/contents/ \\
        -H "$AUTH_HEADER"
    ```

    **Caching:**
    Uses Redis cache with 1-hour TTL. Content categories are fairly stable.
    """

    queryset = Content.objects.all()
    serializer_class = ContentSerializer
    permission_classes = [IsAuthenticated, CanAccessHiddenContent]
    lookup_field = "hash"

    def list(self, request, *args, **kwargs):
        # Build cache key from params
        cache_params = {
            "hidden": "true" if resolve_hidden_mode(request) else "false",
        }

        # Try cache (7 days - permanent until media_pipeline clears)
        cached = redis_cache.get_global("contents:list", cache_params)
        if cached is not None:
            return Response(cached)

        # Cache miss - fetch from DB
        response = super().list(request, *args, **kwargs)

        # Cache the response data (7 days TTL)
        redis_cache.set_global(
            "contents:list", response.data, cache_params, ttl=60 * 60 * 24 * 7
        )

        return response


@extend_schema(tags=["Genres"])
class GenreViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Genres API - Browse movie and media genres.

    Genres are used to categorize content (e.g., Action, Comedy, Drama, Horror).

    **How to use:**
    - GET /genres/ - List all genres
    - GET /genres/{id}/ - Get details of a specific genre

    **Example request:**
    ```bash
    curl http://localhost:8000/genres/ \\
        -H "$AUTH_HEADER"
    ```

    **Response includes:**
    - Genre name and description
    - Cover image and credits
    - Featured status and display order
    """

    queryset = Genre.objects.all()
    serializer_class = GenreSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        queryset = apply_hidden_filter(queryset, self.request)
        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(name__icontains=search)
        ordering = resolve_ordering(
            self.request,
            allowed={"name", "-name", "created_date", "-created_date"},
            default="name",
        )
        return queryset.order_by(ordering)

    def list(self, request, *args, **kwargs):
        # Build cache key from params
        cache_params = {
            "hidden": "true" if resolve_hidden_mode(request) else "false",
            "search": request.query_params.get("search"),
            "page": request.query_params.get("page", "1"),
            "ordering": request.query_params.get("ordering", ""),
        }

        # Try cache (7 days - permanent until media_pipeline clears)
        cached = redis_cache.get_global("genres:list", cache_params)
        if cached is not None:
            return Response(cached)

        # Cache miss - fetch from DB
        response = super().list(request, *args, **kwargs)

        # Cache the response data (7 days TTL)
        redis_cache.set_global(
            "genres:list", response.data, cache_params, ttl=60 * 60 * 24 * 7
        )

        return response


@extend_schema(tags=["Tags"])
class TagViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Tags API - Browse tags and actors.

    Tags are typically used to represent actors, directors, or other metadata
    associated with movies and media content.

    **How to use:**
    - GET /tags/ - List all tags
    - GET /tags/{id}/ - Get details of a specific tag

    **Example request:**
    ```bash
    curl http://localhost:8000/tags/ \\
        -H "$AUTH_HEADER"
    ```

    **Response includes:**
    - Tag name
    - Cover image (typically actor photo)
    - Display order
    """

    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        queryset = super().get_queryset()
        queryset = apply_hidden_filter(queryset, self.request)
        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(name__icontains=search)
        ordering = resolve_ordering(
            self.request,
            allowed={"name", "-name", "created_date", "-created_date"},
            default="name",
        )
        return queryset.order_by(ordering)

    def list(self, request, *args, **kwargs):
        # Build cache key from params
        cache_params = {
            "hidden": "true" if resolve_hidden_mode(request) else "false",
            "search": request.query_params.get("search"),
            "page": request.query_params.get("page", "1"),
            "ordering": request.query_params.get("ordering", ""),
        }

        # Try cache (7 days - permanent until media_pipeline clears)
        cached = redis_cache.get_global("tags:list", cache_params)
        if cached is not None:
            return Response(cached)

        # Cache miss - fetch from DB
        response = super().list(request, *args, **kwargs)

        # Cache the response data (7 days TTL)
        redis_cache.set_global(
            "tags:list", response.data, cache_params, ttl=60 * 60 * 24 * 7
        )

        return response


@extend_schema(tags=["TV Shows"])
@extend_schema(
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content. Regular users will always see only public content (hidden=false).",
            required=False,
        ),
    ]
)
class MediaViewSet(HiddenFilterMixin, viewsets.ReadOnlyModelViewSet):
    """
    TV Shows API - Browse TV shows and series.

    Media represents TV shows, series, and serialized content organized into seasons.
    Each media item can have multiple seasons, which contain episodes.

    **How to use:**
    - GET /media/ - List all TV shows/media
    - GET /media/{hash}/ - Get details of a specific show

    **Example request:**
    ```bash
    curl http://localhost:8000/media/ \\
        -H "$AUTH_HEADER"
    ```

    **Response includes:**
    - Show metadata (name, description, date)
    - Associated content category
    - Genres
    - Cover image

    **Caching:**
    Uses Redis cache with 15-minute TTL. TV shows list changes frequently with new episodes.
    """

    queryset = Media.objects.all()
    serializer_class = MediaSerializer
    permission_classes = [IsAuthenticated, CanAccessHiddenContent]
    lookup_field = "hash"

    def list(self, request, *args, **kwargs):
        # Build cache key from params
        cache_params = {
            "hidden": "true" if resolve_hidden_mode(request) else "false",
        }

        # Try cache (7 days - permanent until media_pipeline clears)
        cached = redis_cache.get_global("media:list", cache_params)
        if cached is not None:
            visible_media = filter_visible(Media.objects.all(), request)
            watchlist_hashes = set(
                WatchList.objects.filter(
                    user=request.user, media__in=visible_media
                ).values_list("media__hash", flat=True)
            )
            rows = cached.get("results", []) if isinstance(cached, dict) else cached
            if isinstance(rows, list):
                for item in rows:
                    item["is_watchlist"] = item.get("hash") in watchlist_hashes
            return Response(cached)

        # Cache miss - fetch from DB
        response = super().list(request, *args, **kwargs)

        # Cache the response data (7 days TTL)
        redis_cache.set_global(
            "media:list", response.data, cache_params, ttl=60 * 60 * 24 * 7
        )

        return response

    @action(detail=True, methods=["post"], url_path="toggle-watchlist")
    def toggle_watchlist(self, request, hash=None):
        """Add or remove an entire series from the user's watchlist."""
        media = self.get_object()
        watchlist_item = WatchList.objects.filter(
            user=request.user, media=media
        ).first()

        if watchlist_item:
            watchlist_item.delete()
            in_watchlist = False
            signal_type = "watchlist_remove"
        else:
            WatchList.objects.create(user=request.user, media=media)
            in_watchlist = True
            signal_type = "watchlist_add"

        track_interaction_signal(
            user=request.user,
            signal_type=signal_type,
            media=media,
            metadata={"source": "media.toggle_watchlist"},
        )
        invalidate_user_personalized_cache(request.user.id)
        return Response({"in_watchlist": in_watchlist})


@extend_schema(tags=["TV Shows"])
@extend_schema(
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content. Regular users will always see only public content (hidden=false).",
            required=False,
        ),
    ]
)
@method_decorator(cache_page(60 * 5), name="dispatch")
class SeasonViewSet(HiddenFilterMixin, viewsets.ReadOnlyModelViewSet):
    """
    Seasons API - Browse TV show seasons.

    Seasons organize episodes within a TV show/media. Each season belongs to
    a media item and contains multiple episodes.

    **How to use:**
    - GET /seasons/ - List all seasons
    - GET /seasons/{id}/ - Get details of a specific season

    **Example request:**
    ```bash
    curl http://localhost:8000/seasons/ \\
        -H "$AUTH_HEADER"
    ```

    **Response includes:**
    - Season number and title
    - Associated media (show) information
    - Release date
    """

    queryset = Season.objects.all()
    serializer_class = SeasonSerializer
    permission_classes = [IsAuthenticated, CanAccessHiddenContent]


@extend_schema(tags=["TV Shows"])
@extend_schema(
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content. Regular users will always see only public content (hidden=false).",
            required=False,
        ),
    ]
)
class EpisodeViewSet(HiddenFilterMixin, viewsets.ReadOnlyModelViewSet):
    """
    Episodes API - Browse TV show episodes.

    Episodes are individual video files within a season. Each episode belongs
    to a season and contains the actual media file, subtitles, and metadata.

    **How to use:**
    - GET /episodes/ - List all episodes
    - GET /episodes/{hash}/ - Get details of a specific episode

    **Example request:**
    ```bash
    curl http://localhost:8000/episodes/ \\
        -H "$AUTH_HEADER"
    ```

    **Response includes:**
    - Episode title, number, and description
    - Associated season information
    - Media file URL and cover image
    - Video technical details (duration, resolution)
    - View count and subtitle information
    - Tags (actors/crew)
    """

    queryset = Episode.objects.all()
    serializer_class = EpisodeSerializer
    permission_classes = [IsAuthenticated, CanAccessHiddenContent]
    lookup_field = "hash"

    @extend_schema(
        summary="Toggle Watchlist",
        description="Add or remove episode from user's watchlist",
        request=None,
        responses={
            200: OpenApiResponse(
                description="Success",
                response={
                    "type": "object",
                    "properties": {"in_watchlist": {"type": "boolean"}},
                },
            ),
            404: OpenApiResponse(description="Episode not found"),
        },
    )
    @action(detail=True, methods=["post"], url_path="toggle-watchlist")
    def toggle_watchlist(self, request, hash=None):
        from .models import WatchList

        episode = self.get_object()
        watchlist_item = WatchList.objects.filter(
            user=request.user, episode=episode
        ).first()

        if watchlist_item:
            watchlist_item.delete()
            in_watchlist = False
            track_interaction_signal(
                user=request.user,
                signal_type="watchlist_remove",
                episode=episode,
                media=episode.season.media if episode.season else None,
                metadata={"source": "episodes.toggle_watchlist"},
            )
        else:
            WatchList.objects.create(user=request.user, episode=episode)
            in_watchlist = True
            track_interaction_signal(
                user=request.user,
                signal_type="watchlist_add",
                episode=episode,
                media=episode.season.media if episode.season else None,
                metadata={"source": "episodes.toggle_watchlist"},
            )

        invalidate_user_personalized_cache(request.user.id)

        return Response({"in_watchlist": in_watchlist})


@extend_schema(tags=["Movies"])
@extend_schema(
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content. Regular users will always see only public content (hidden=false).",
            required=False,
        ),
        OpenApiParameter(
            name="genre",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Filter movies by genre hash. Multiple values can be separated by comma.",
            required=False,
        ),
        OpenApiParameter(
            name="tag",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Filter movies by tag hash (actors). Multiple values can be separated by comma.",
            required=False,
        ),
        OpenApiParameter(
            name="ordering",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Order results by field. Available fields: title, date, created_date, views, duration. Prefix with '-' for descending order (e.g., '-created_date').",
            required=False,
        ),
        OpenApiParameter(
            name="search",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Search movies by title or description.",
            required=False,
        ),
        OpenApiParameter(
            name="page",
            type=int,
            location=OpenApiParameter.QUERY,
            description="Page number for pagination.",
            required=False,
        ),
        OpenApiParameter(
            name="page_size",
            type=int,
            location=OpenApiParameter.QUERY,
            description="Number of items per page (default: 20, max: 100).",
            required=False,
        ),
    ]
)
class MovieViewSet(HiddenFilterMixin, viewsets.ReadOnlyModelViewSet):
    """
    Movies API - Browse, filter, and search movie catalog.

    **How to use:**
    - GET /movies/ - List all movies (paginated)
    - GET /movies/{hash}/ - Get detailed information about a specific movie
    - GET /movies/recently-added/ - Get the last 10 recently added movies

    **Authentication Required:**
    All endpoints require a valid JWT token in the Authorization header:
    `Authorization: Bearer <your_access_token>`

    **Hidden Content Access:**
    - **Superusers**: Can see hidden movies by adding `?hidden=true` to the request
    - **Regular users**: Can only see public movies, `?hidden=true` parameter is ignored

    **Filtering:**
    - By genre: `?genre=abc-123` or `?genre=abc-123,def-456`
    - By tag: `?tag=abc-123` or `?tag=abc-123,def-456`
    - Search: `?search=inception`

    **Ordering:**
    - By title: `?ordering=title` (A-Z) or `?ordering=-title` (Z-A)
    - By date: `?ordering=date` or `?ordering=-date`
    - By created: `?ordering=created_date` or `?ordering=-created_date`
    - By views: `?ordering=views` or `?ordering=-views`
    - By duration: `?ordering=duration` or `?ordering=-duration`

    **Pagination:**
    - Default: 20 items per page
    - Custom: `?page_size=50` (max: 100)
    - Navigation: `?page=2`

    **Example requests:**
    ```bash
    # List all public movies
    curl http://localhost:8000/movies/ \\
        -H "$AUTH_HEADER"

    # Filter by genre and order by date
    curl "http://localhost:8000/movies/?genre=abc-123&ordering=-date" \\
        -H "$AUTH_HEADER"

    # Search and paginate
    curl "http://localhost:8000/movies/?search=matrix&page=1&page_size=10" \\
        -H "$AUTH_HEADER"

    # Get recently added movies
    curl http://localhost:8000/movies/recently-added/ \\
        -H "$AUTH_HEADER"
    ```

    **Response includes:**
    - Movie metadata (title, description, date)
    - Genres and tags (actors)
    - Media file URL and cover image
    - Video technical details (duration, resolution)
    - View count and subtitle information

    **Caching:**
    Uses Redis cache with 15-minute TTL. User-specific data (watchlist, progress)
    is overlaid on top of cached global data for optimal performance.
    """

    queryset = Movie.objects.all()
    serializer_class = MovieSerializer
    permission_classes = [IsAuthenticated, CanAccessHiddenContent]
    lookup_field = "hash"

    def get_queryset(self):
        queryset = super().get_queryset()

        if self.action == "list":
            queryset = queryset.select_related("subtitle").prefetch_related(
                Prefetch("genre", filter_visible(Genre.objects.all(), self.request)),
                Prefetch("tag", filter_visible(Tag.objects.all(), self.request)),
                "audio_tracks",
            ).annotate(
                viewer_saved=Exists(WatchList.objects.filter(user=self.request.user, movie_id=OuterRef("pk"))),
                captions_ready=Exists(AISubtitleTrack.objects.filter(movie_id=OuterRef("pk"), status="completed"))
                | Exists(SubtitleRealtime.objects.filter(movie_id=OuterRef("pk"), status="completed")),
            )

        # Filtrar por gênero
        genre = self.request.query_params.get("genre")
        if genre:
            genre_hashes = [g.strip() for g in genre.split(",")]
            queryset = queryset.filter(genre__hash__in=genre_hashes).distinct()

        # Filtrar por tag
        tag = self.request.query_params.get("tag")
        if tag:
            tag_hashes = [t.strip() for t in tag.split(",")]
            queryset = queryset.filter(tag__hash__in=tag_hashes).distinct()

        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(Q(title__icontains=search) | Q(description__icontains=search))
        ordering = self.request.query_params.get("ordering")
        if search and ordering == "relevance":
            return queryset.annotate(match_order=Case(
                When(title__iexact=search, then=0),
                When(title__istartswith=search, then=1),
                When(title__icontains=search, then=2),
                default=3,
            )).order_by("match_order", "-created_date", "-pk")

        if not ordering or ordering.removeprefix("-") not in {"title", "date", "created_date", "views", "duration"}:
            ordering = "-created_date"
        return queryset.order_by(ordering, "-pk")

    def list(self, request, *args, **kwargs):
        """List movies with Redis cache + user overlay pattern."""
        from .models import WatchList

        # Build cache key from params
        cache_params = {
            "revision": redis_cache.get("catalog:revision") or 0,
            "hidden": "true" if resolve_hidden_mode(request) else "false",
            "genre": request.query_params.get("genre"),
            "tag": request.query_params.get("tag"),
            "search": request.query_params.get("search"),
            "ordering": request.query_params.get("ordering"),
            "page": request.query_params.get("page", "1"),
            "page_size": request.query_params.get("page_size", "20"),
        }

        # Try global cache (7 days - permanent until media_pipeline clears)
        cached = redis_cache.get_global("movies:list", cache_params)
        if cached is not None:
            # Overlay user-specific data (watchlist) using the same key the
            # serializer produces (is_watchlist), restricted to movies the
            # requester may actually see.
            visible_movies = filter_visible(Movie.objects.all(), request)
            user_watchlist = set(
                WatchList.objects.filter(
                    user=request.user, movie__in=visible_movies
                ).values_list("movie__hash", flat=True)
            )

            # Enrich cached results with user data
            if isinstance(cached, dict) and "results" in cached:
                for movie in cached["results"]:
                    movie["is_watchlist"] = movie.get("hash") in user_watchlist

            return Response(cached)

        # Cache miss - fetch from DB
        response = super().list(request, *args, **kwargs)

        # Cache the response data (7 days TTL)
        redis_cache.set_global(
            "movies:list", response.data, cache_params, ttl=60 * 60 * 24 * 7
        )

        return response

    @extend_schema(
        summary="Toggle Watchlist",
        description="Add or remove movie from user's watchlist",
        request=None,
        responses={
            200: OpenApiResponse(
                description="Success",
                response={
                    "type": "object",
                    "properties": {"in_watchlist": {"type": "boolean"}},
                },
            ),
            404: OpenApiResponse(description="Movie not found"),
        },
    )
    @action(detail=True, methods=["post"], url_path="toggle-watchlist")
    def toggle_watchlist(self, request, hash=None):
        from .models import WatchList

        movie = self.get_object()
        watchlist_item = WatchList.objects.filter(
            user=request.user, movie=movie
        ).first()

        if watchlist_item:
            watchlist_item.delete()
            in_watchlist = False
            track_interaction_signal(
                user=request.user,
                signal_type="watchlist_remove",
                movie=movie,
                metadata={"source": "movies.toggle_watchlist"},
            )
        else:
            WatchList.objects.create(user=request.user, movie=movie)
            in_watchlist = True
            track_interaction_signal(
                user=request.user,
                signal_type="watchlist_add",
                movie=movie,
                metadata={"source": "movies.toggle_watchlist"},
            )

        invalidate_user_personalized_cache(request.user.id)

        return Response({"in_watchlist": in_watchlist})


@extend_schema(
    summary="Get User Profile",
    description="""
    Returns the authenticated user's profile information.

    This endpoint provides details about the current user including:
    - Basic information (id, username, email)
    - Personal details (first_name, last_name)
    - Permission levels (is_staff, is_superuser)

    Authentication required: JWT Bearer token in Authorization header.

    Example usage:
    ```
    GET /profile/
    Authorization: Bearer <access_token>
    ```
    """,
    responses={
        200: UserProfileSerializer,
        401: OpenApiResponse(description="Unauthorized - Invalid or missing token"),
    },
    tags=["Authentication"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def profile_view(request):
    """Return the current user's profile information"""
    serializer = UserProfileSerializer(request.user)
    return Response(serializer.data)


@extend_schema(
    summary="Get User Viewing Activity",
    description="Recent movie and episode progress plus lightweight library totals.",
    tags=["Authentication"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def profile_activity_view(request):
    """Return a visibility-safe, mixed timeline of the user's recent viewing."""
    hidden_mode = resolve_hidden_mode(request)
    try:
        limit = max(1, min(int(request.query_params.get("limit", 8)), 24))
    except (TypeError, ValueError):
        limit = 8

    movie_progress = list(
        Progress.objects.filter(
            user=request.user,
            movie__in=filter_visible(Movie.objects.all(), hidden_mode=hidden_mode),
            movie__isnull=False,
            time__gt=0,
        )
        .select_related("movie")
        .order_by("-modified_date")
    )
    episode_progress = list(
        Progress.objects.filter(
            user=request.user,
            episode__in=filter_visible(
                Episode.objects.all(), hidden_mode=hidden_mode
            ),
            episode__isnull=False,
            time__gt=0,
        )
        .select_related("episode__season__media")
        .order_by("-modified_date")
    )

    entries = []
    completed = 0
    series_ids = set()

    for progress in movie_progress:
        movie = progress.movie
        duration = movie.duration or 0
        if duration and (progress.time or 0) / duration >= 0.95:
            completed += 1
        entries.append(
            {
                "hash": movie.hash,
                "type": "movie",
                "title": movie.title,
                "subtitle": str(movie.date.year) if movie.date else "",
                "cover": media_url(movie.cover.url) if movie.cover else None,
                "backdrop": media_url(movie.backdrop.url)
                if movie.backdrop
                else None,
                "url": f"/player/{movie.hash}",
                "progress": {"time": progress.time or 0, "duration": duration},
                "watched_at": progress.modified_date,
            }
        )

    for progress in episode_progress:
        episode = progress.episode
        media = episode.season.media
        duration = episode.duration or 0
        series_ids.add(media.id)
        if duration and (progress.time or 0) / duration >= 0.95:
            completed += 1
        episode_label = f"S{episode.season.number:02d}E{episode.number:02d}"
        entries.append(
            {
                "hash": episode.hash,
                "type": "episode",
                "title": media.name,
                "subtitle": f"{episode_label} · {episode.title}",
                "cover": media_url(episode.cover.url)
                if episode.cover
                else media_url(media.cover.url)
                if media.cover
                else None,
                "backdrop": media_url(media.backdrop.url)
                if media.backdrop
                else None,
                "url": f"/player/{episode.hash}",
                "progress": {"time": progress.time or 0, "duration": duration},
                "watched_at": progress.modified_date,
            }
        )

    entries.sort(key=lambda item: item["watched_at"], reverse=True)
    return Response(
        {
            "results": entries[:limit],
            "summary": {
                "titles_started": len(entries),
                "completed": completed,
                "series_started": len(series_ids),
            },
        }
    )


@extend_schema(
    summary="Get Personalized Home Feed (V3)",
    description="""
    Returns an aggregated personalized home payload optimized for low-latency rendering.

    Includes:
    - dynamic_recently_added (fresh + relevant)
    - continue_watching
    - recommended (hybrid with reason tags)
    - public playlists

    Uses user-aware Redis caching and returns reason tags per recommendation.
    """,
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this to view hidden content.",
            required=False,
        ),
        OpenApiParameter(
            name="limit",
            type=int,
            location=OpenApiParameter.QUERY,
            description="Number of items per personalized rail (default: 10)",
            required=False,
        ),
    ],
    responses={200: OpenApiResponse(description="Aggregated personalized feed")},
    tags=["Home"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def home_feed_view(request):
    """Aggregated personalized feed for the main home page."""
    from .recommendation import RecommendationEngine

    mode = resolve_hidden_mode(request)
    hidden_param = "true" if mode else "false"
    try:
        limit = int(request.query_params.get("limit", 10))
    except (TypeError, ValueError):
        limit = 10
    limit = max(3, min(limit, 30))
    rotation_slot = _home_rotation_slot()

    cache_params = {
        "hidden": hidden_param,
        "limit": limit,
        "rotation_slot": rotation_slot,
        "revision": redis_cache.get("catalog:revision") or 0,
    }
    cached = redis_cache.get_user(
        request.user.id, HOME_FEED_USER_RESOURCE, cache_params
    )
    if cached is not None:
        return Response(cached)

    watchlist_hashes, progress_map = build_user_movie_overlay(
        request.user, hidden_param=hidden_param
    )

    # Personalized rails
    recommendation_pool_limit = min(90, max(limit * 3, limit))
    engine = RecommendationEngine(
        request.user, limit=recommendation_pool_limit, request=request
    )
    dynamic_recent = engine.get_dynamic_recently_added(limit=limit)
    ranked_recommendations = engine.get_ranked_recommendations()

    recent_payload = [
        serialize_home_movie(
            item["movie"],
            watchlist_hashes=watchlist_hashes,
            progress_map=progress_map,
            reason=item.get("reason"),
            reason_tag=item.get("reason_tag"),
            score=item.get("score"),
        )
        for item in dynamic_recent
    ]

    recommendation_pool = [
        serialize_home_movie(
            item["movie"],
            watchlist_hashes=watchlist_hashes,
            progress_map=progress_map,
            reason=item.get("reason"),
            reason_tag=item.get("reason_tag"),
            score=item.get("score"),
        )
        for item in ranked_recommendations
    ]
    recommended_payload = _select_home_recommendations(
        recommendation_pool,
        limit=limit,
        user_id=request.user.id,
        rotation_slot=rotation_slot,
    )

    # Continue watching rail (optimized query and single pass overlay)
    progress_entries = (
        Progress.objects.filter(user=request.user, time__gt=0)
        .filter(
            Q(movie__hidden=mode, time__lt=F("movie__duration") * 0.95)
            | Q(movie__isnull=True, episode__in=filter_visible(Episode.objects.all(), request),
                time__lt=F("episode__duration") * 0.95)
        )
        .select_related("movie", "episode__season__media")
        .prefetch_related("movie__genre", "movie__tag")
        .order_by("-modified_date")
    )
    continue_watching_payload = []
    seen_hashes = set()
    for progress in progress_entries.iterator(chunk_size=32):
        if len(continue_watching_payload) >= limit:
            break
        if progress.episode_id and not progress.movie_id:
            episode = progress.episode
            show = episode.season.media
            if show.hash in seen_hashes:
                continue
            seen_hashes.add(show.hash)
            art = episode.cover or show.backdrop or show.cover
            continue_watching_payload.append({
                "type": "episode", "hash": episode.hash,
                "title": f"{show.name} · T{episode.season.number} E{episode.number} — {episode.title}",
                "cover": media_url(art.url) if art else None,
                "backdrop": media_url(art.url) if art else None,
                "duration": episode.duration,
                "progress": {"time": progress.time, "duration": episode.duration},
                "reason_tag": "continue_watching",
            })
            continue
        movie = progress.movie
        if not movie or movie.hash in seen_hashes or not movie.duration:
            continue
        pct = (progress.time / movie.duration) * 100 if movie.duration > 0 else 0
        if pct <= 0 or pct >= 95:
            continue
        seen_hashes.add(movie.hash)
        continue_watching_payload.append(
            serialize_home_movie(
                movie,
                watchlist_hashes=watchlist_hashes,
                progress_map=progress_map,
                reason="Continue watching",
                reason_tag="continue_watching",
                score=1.0 - min(max(pct / 100, 0), 1),
            )
        )
        if len(continue_watching_payload) >= limit:
            break

    # Global playlists cache (shared) + user overlay
    global_playlist_cache_params = {"hidden": hidden_param}
    global_playlists = redis_cache.get_global(
        HOME_FEED_GLOBAL_PLAYLISTS_RESOURCE, global_playlist_cache_params
    )
    if global_playlists is None:
        global_playlists = build_home_playlists_payload(hidden_param=hidden_param)
        redis_cache.set_global(
            HOME_FEED_GLOBAL_PLAYLISTS_RESOURCE,
            global_playlists,
            global_playlist_cache_params,
            ttl=redis_cache.TTL_LONG,
        )

    playlists_payload = []
    for playlist in global_playlists:
        playlist_movies = []
        for movie in playlist.get("movies", []):
            item = dict(movie)
            movie_hash = item.get("hash")
            item["is_watchlist"] = movie_hash in watchlist_hashes
            item["progress"] = progress_map.get(movie_hash)
            playlist_movies.append(item)
        playlists_payload.append(
            {
                "hash": playlist.get("hash"),
                "name": playlist.get("name"),
                "cover": playlist.get("cover"),
                "movies": playlist_movies,
            }
        )

    playlists_payload = _rotate_home_items(
        playlists_payload,
        user_id=request.user.id,
        rotation_slot=rotation_slot,
        salt="playlist-order",
    )
    for playlist in playlists_payload:
        playlist["movies"] = _rotate_home_items(
            playlist["movies"],
            user_id=request.user.id,
            rotation_slot=rotation_slot,
            salt=f"playlist:{playlist.get('hash')}",
        )

    payload = {
        "version": "v3",
        "generated_at": timezone.now().isoformat(),
        "hero": _select_home_hero(
            recent_payload,
            recommended_payload,
            user_id=request.user.id,
            rotation_slot=rotation_slot,
        ),
        "rails": {
            "recently_added": recent_payload,
            "continue_watching": continue_watching_payload,
            "recommended": recommended_payload,
            "playlists": playlists_payload,
        },
    }

    # Additive discovery surfaces. The feed is the home page's lifeline, so a
    # failure here degrades to empty rails instead of breaking the response.
    hidden_mode = resolve_hidden_mode(request)
    try:
        from .discovery import coverage as discovery_coverage
        from .discovery import extra_rails as discovery_extra_rails

        payload["extra_rails"] = discovery_extra_rails(
            request.user,
            hidden_mode=hidden_mode,
            limit=limit,
            rotation_slot=rotation_slot,
        )
        payload["coverage"] = discovery_coverage(request.user, hidden_mode=hidden_mode)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("home feed discovery surfaces unavailable: %s", exc)
        payload["extra_rails"] = []
        payload["coverage"] = None

    # Public playlists also participate in discovery collections. Avoid
    # rendering the same collection twice on the same home response.
    displayed_playlist_collections = {
        rail["id"].removeprefix("collection:pl-")
        for rail in payload["extra_rails"]
        if rail.get("id", "").startswith("collection:pl-")
    }
    payload["rails"]["playlists"] = [
        playlist
        for playlist in playlists_payload
        if playlist.get("hash") not in displayed_playlist_collections
    ]

    redis_cache.set_user(
        request.user.id,
        HOME_FEED_USER_RESOURCE,
        payload,
        cache_params,
        ttl=redis_cache.TTL_SHORT,
    )
    return Response(payload)


@extend_schema(
    summary="Get Recently Added Movies",
    description="""
    Returns the last 10 movies added to the platform, ordered by creation date (newest first).

    This endpoint is useful for displaying "Recently Added" sections on the homepage.

    **Authentication Required:**
    Requires a valid JWT token in the Authorization header.

    **Hidden Content:**
    - Regular users will only see public movies (hidden=false)
    - Superusers can see all movies if they pass `?hidden=true`

    **Response:**
    Returns an array of up to 10 movie objects with full details including:
    - Movie metadata (title, description, date)
    - Genres and tags
    - Cover image and media file
    - Technical details (duration, resolution)
    - View count

    Example usage:
    ```bash
    curl http://localhost:8000/movies/recently-added/ \\
        -H "$AUTH_HEADER"
    ```
    """,
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content.",
            required=False,
        ),
    ],
    responses={
        200: MovieSerializer(many=True),
        401: OpenApiResponse(description="Unauthorized - Invalid or missing token"),
    },
    tags=["Movies"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def movies_recently_added_view(request):
    """Return dynamic recently added movies (fresh + relevant)"""
    from .recommendation import RecommendationEngine

    hidden_param = "true" if resolve_hidden_mode(request) else "false"
    limit = int(request.query_params.get("limit", 10))
    limit = max(3, min(limit, 30))

    cache_params = {"hidden": hidden_param, "limit": limit}
    cached = redis_cache.get_user(
        request.user.id, "movies:dynamic-recent:v2", cache_params
    )
    if cached is not None:
        return Response(cached)

    watchlist_hashes, progress_map = build_user_movie_overlay(
        request.user, hidden_param=hidden_param
    )
    engine = RecommendationEngine(request.user, limit=limit, request=request)
    dynamic_recent = engine.get_dynamic_recently_added(limit=limit)

    data = [
        serialize_home_movie(
            item["movie"],
            watchlist_hashes=watchlist_hashes,
            progress_map=progress_map,
            reason=item.get("reason"),
            reason_tag=item.get("reason_tag"),
            score=item.get("score"),
        )
        for item in dynamic_recent
    ]

    redis_cache.set_user(
        request.user.id,
        "movies:dynamic-recent:v2",
        data,
        cache_params,
        ttl=redis_cache.TTL_SHORT,
    )
    return Response(data)


@extend_schema(
    summary="Get Recommended Movies",
    description="""
    Returns personalized movie recommendations based on user's viewing history and preferences.

    **Recommendation Algorithm:**
    The system uses a hybrid recommendation approach combining:

    1. **Collaborative Filtering**: Recommends movies watched by similar users
       - Finds users with similar viewing patterns
       - Suggests what those users enjoyed
       - Ranks by popularity among similar users

    2. **Content-Based Filtering**: Recommends based on genres/tags
       - Analyzes user's watched movies and watchlist
       - Finds movies with matching genres/tags
       - Prioritizes high-match content

    3. **Similar Movies** (when hash parameter provided):
       - Full-text search similarity
       - Genre/tag matching
       - Combined relevance scoring

    **Parameters:**
    - `hash` (optional): Get movies similar to a specific movie
    - `limit` (optional): Number of recommendations (default: 10)

    **How it works:**
    - Without hash: Returns personalized recommendations for the user
    - With hash: Returns movies similar to the specified movie
    - Combines multiple strategies to ensure variety and relevance
    - Excludes movies user has already watched or added to watchlist

    **Example usage:**
    ```bash
    # Get personalized recommendations
    curl http://localhost:8000/movies/recommended/ \\
      -H "Authorization: Bearer <token>"

    # Get movies similar to a specific movie
    curl http://localhost:8000/movies/recommended/?hash=abc123&limit=15 \\
      -H "Authorization: Bearer <token>"
    ```
    """,
    parameters=[
        OpenApiParameter(
            name="hash",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Movie hash to find similar movies (optional)",
            required=False,
        ),
        OpenApiParameter(
            name="limit",
            type=int,
            location=OpenApiParameter.QUERY,
            description="Number of recommendations to return (default: 10)",
            required=False,
        ),
        OpenApiParameter(
            name="surface",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Recommendation surface context (e.g., home, player, details).",
            required=False,
        ),
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content.",
            required=False,
        ),
    ],
    responses={
        200: MovieSerializer(many=True),
        401: OpenApiResponse(description="Unauthorized - Invalid or missing token"),
    },
    tags=["Movies"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def movies_recommended_view(request):
    """Return personalized movie recommendations"""
    from .recommendation import RecommendationEngine

    movie_hash = request.query_params.get("hash")
    surface = request.query_params.get("surface", "default")
    limit = int(request.query_params.get("limit", 10))
    limit = max(3, min(limit, 30))
    hidden_param = "true" if resolve_hidden_mode(request) else "false"

    cache_params = {
        "hidden": hidden_param,
        "hash": movie_hash,
        "limit": limit,
        "surface": surface,
    }
    cached = redis_cache.get_user(
        request.user.id, "movies:recommended:v2", cache_params
    )
    if cached is not None:
        return Response(cached)

    watchlist_hashes, progress_map = build_user_movie_overlay(
        request.user, hidden_param=hidden_param
    )

    engine = RecommendationEngine(request.user, limit=limit, request=request)
    ranked = engine.get_ranked_recommendations(movie_hash=movie_hash)
    data = [
        serialize_home_movie(
            item["movie"],
            watchlist_hashes=watchlist_hashes,
            progress_map=progress_map,
            reason=item.get("reason"),
            reason_tag=item.get("reason_tag"),
            score=item.get("score"),
        )
        for item in ranked
    ]
    for item in data:
        item["surface"] = surface

    redis_cache.set_user(
        request.user.id,
        "movies:recommended:v2",
        data,
        cache_params,
        ttl=redis_cache.TTL_SHORT,
    )
    return Response(data)


@extend_schema(
    summary="Continue Watching",
    description="""
    Returns movies the user is currently watching (progress between 0% and 95%).

    Movies are ordered by most recently watched first (based on progress modification date).
    Limited to 10 movies maximum. Excludes movies where progress is >= 95% of duration.

    Each movie includes:
    - Full movie details
    - User's current progress (time and duration)

    Authentication required: JWT Bearer token.
    """,
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden content.",
            required=False,
        ),
        OpenApiParameter(
            name="limit",
            type=int,
            location=OpenApiParameter.QUERY,
            description="Maximum number of movies to return (default: 10)",
            required=False,
        ),
    ],
    responses={
        200: MovieSerializer(many=True),
        401: OpenApiResponse(description="Unauthorized"),
    },
    tags=["Movies"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def movies_continue_watching_view(request):
    """Return movies user is currently watching (0% < progress < 95%)"""
    import logging

    from .models import Progress

    logger = logging.getLogger(__name__)

    try:
        limit = int(request.query_params.get("limit", 10))

        # Get all progress for user (only movies, not episodes)
        progress_entries = Progress.objects.filter(
            user=request.user, movie__isnull=False
        ).select_related("movie")

        # Apply hidden filter based on user permissions
        if request.user.is_superuser:
            hidden_param = "true" if resolve_hidden_mode(request) else "false"
            if hidden_param == "true":
                # Superuser requested ONLY hidden content
                progress_entries = progress_entries.filter(movie__hidden=True)
            else:
                # Superuser requested ONLY non-hidden content
                progress_entries = progress_entries.filter(movie__hidden=False)
        else:
            # Regular users NEVER see hidden content
            progress_entries = progress_entries.filter(movie__hidden=False)

        progress_entries = progress_entries.order_by("-modified_date")

        logger.info(
            f"Found {progress_entries.count()} progress entries for user {request.user.username}"
        )

        # Filter movies with progress between 0% and 95%
        continue_watching = []
        seen_hashes = set()  # Avoid duplicates

        for progress in progress_entries:
            if not progress.movie:
                logger.info("Progress entry has no movie, skipping")
                continue

            # Skip if already added
            if progress.movie.hash in seen_hashes:
                logger.info(f"Movie {progress.movie.title} already added, skipping")
                continue

            # Check if has valid duration and time
            if not progress.movie.duration:
                logger.info(f"Movie {progress.movie.title} has no duration, skipping")
                continue

            if not progress.time or progress.time <= 0:
                logger.info(
                    f"Movie {progress.movie.title} has no valid time ({progress.time}), skipping"
                )
                continue

            progress_percentage = (progress.time / progress.movie.duration) * 100
            logger.info(
                f"Movie {progress.movie.title}: time={progress.time}s, duration={progress.movie.duration}s, progress={progress_percentage:.2f}%"
            )

            if progress_percentage < 95:
                continue_watching.append(progress.movie)
                seen_hashes.add(progress.movie.hash)

                if len(continue_watching) >= limit:
                    break
            else:
                logger.info(f"Movie {progress.movie.title} progress >= 95%, skipping")

        logger.info(f"Returning {len(continue_watching)} movies for continue watching")

        serializer = MovieSerializer(continue_watching, many=True)
        data = serializer.data

        # Add progress for each movie (get the most recent progress if multiple exist)
        for item in data:
            try:
                progress = (
                    Progress.objects.filter(user=request.user, movie__hash=item["hash"])
                    .order_by("-modified_date")
                    .first()
                )
                if progress:
                    item["progress"] = {
                        "time": progress.time,
                        "duration": next(
                            (
                                m.duration
                                for m in continue_watching
                                if m.hash == item["hash"]
                            ),
                            0,
                        ),
                    }
                else:
                    item["progress"] = None
            except Exception:
                item["progress"] = None

        return Response(data)
    except Exception as e:
        logger.error(f"Error in continue_watching_view: {str(e)}")
        # Return empty list on error instead of failing
        return Response([])


@extend_schema(
    summary="List Contents for Menu",
    description="""
    Returns a list of all non-hidden content categories for navigation menu.

    This endpoint provides a simplified list of content categories used to build
    the navigation menu dynamically. Only returns basic information needed for menu:
    - hash: Unique identifier for the content
    - name: Display name for the menu item

    Only non-hidden content is returned. Authentication required: JWT Bearer token.

    Example usage:
    ```
    GET /contents/menu/
    Authorization: Bearer <access_token>
    ```

    Example response:
    ```json
    [
        {"hash": "abc123", "name": "TV Shows"},
        {"hash": "def456", "name": "Anime"},
        {"hash": "ghi789", "name": "Documentaries"}
    ]
    ```
    """,
    responses={
        200: ContentMenuSerializer(many=True),
        401: OpenApiResponse(description="Unauthorized - Invalid or missing token"),
    },
    tags=["Navigation"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def contents_menu_view(request):
    """Return list of contents for navigation menu"""
    # Apply hidden filter based on user permissions
    queryset = apply_hidden_filter(Content.objects.all(), request)
    contents = queryset.order_by("name")
    serializer = ContentMenuSerializer(contents, many=True)
    return Response(serializer.data)


@extend_schema(
    summary="List All Playlists with Movies",
    description="""
    Returns all playlists with their movies ordered from oldest to newest.

    Each playlist includes:
    - Playlist metadata (name, cover)
    - All movies in the playlist ordered by date (oldest first)
    - Respects hidden filter for both playlists and movies

    **Hidden Parameter:**
    - `hidden=false` (default): Returns only non-hidden playlists with non-hidden movies
    - `hidden=true` (superuser only): Returns only hidden playlists with hidden movies

    Example usage:
    ```
    GET /playlists/
    Authorization: Bearer <access_token>
    ```
    """,
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to view hidden playlists.",
            required=False,
        ),
    ],
    responses={
        200: PlaylistSerializer(many=True),
        401: OpenApiResponse(description="Unauthorized - Invalid or missing token"),
    },
    tags=["Playlists"],
)
@api_view(["GET"])
@permission_classes([AllowAny])
def playlists_list_view(request):
    """Return all public playlists (user=None) with their movies"""
    # Apply hidden filter to playlists
    queryset = apply_hidden_filter(Playlist.objects.all(), request)

    # Filter: show only public playlists (user=None)
    queryset = queryset.filter(user=None)

    # Order playlists by name
    playlists = queryset.order_by("name").prefetch_related("movies", "series")

    serializer = PlaylistSerializer(
        playlists, many=True, context={"request": request}
    )
    data = serializer.data

    # Filter movies within each playlist based on hidden parameter
    hidden_param = "true" if resolve_hidden_mode(request) else "false"

    for playlist_data in data:
        if "movies" in playlist_data:
            # Filter movies based on hidden parameter
            if request.user.is_superuser and hidden_param == "true":
                # Keep only hidden movies
                playlist_data["movies"] = [
                    m for m in playlist_data["movies"] if m.get("hidden", False)
                ]
            else:
                # Keep only non-hidden movies
                playlist_data["movies"] = [
                    m for m in playlist_data["movies"] if not m.get("hidden", False)
                ]

            # Sort movies by date (oldest to newest)
            playlist_data["movies"].sort(
                key=lambda m: m.get("date") or m.get("created_date") or ""
            )

        if "series" in playlist_data:
            if request.user.is_superuser and hidden_param == "true":
                playlist_data["series"] = [
                    item
                    for item in playlist_data["series"]
                    if item.get("hidden", False)
                    or item.get("content", {}).get("hidden", False)
                ]
            else:
                playlist_data["series"] = [
                    item
                    for item in playlist_data["series"]
                    if not item.get("hidden", False)
                    and not item.get("content", {}).get("hidden", False)
                ]

    return Response(data)


@extend_schema(
    summary="Get Movie Details for Player",
    description="""
    Returns complete movie details needed for the video player including:
    - Movie metadata (title, description, cover, date)
    - Video file URL with presigned S3 URL
    - Subtitle file (if available) with presigned URL
    - User progress (playback position, volume, speed)
    - Watchlist status
    - Genres and tags

    This endpoint is optimized for the video player page.

    Example usage:
    ```
    GET /movies/{hash}/
    Authorization: Bearer <access_token>
    ```
    """,
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Only superusers can use this parameter to access hidden movies.",
            required=False,
        ),
    ],
    responses={
        200: MovieSerializer,
        404: OpenApiResponse(description="Movie not found"),
        401: OpenApiResponse(description="Unauthorized - Invalid or missing token"),
    },
    tags=["Movies"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def movie_detail_view(request, hash):
    """Return movie details for player"""
    from .models import Progress, WatchList

    try:
        # Visibility enforced by core.visibility (strict per-mode semantics:
        # hidden movies need superuser + ?hidden=true; superusers in hidden
        # mode do not see public movies).
        try:
            movie = get_visible_or_404(
                Movie.objects.prefetch_related("genre", "tag", "audio_tracks"),
                request,
                hash=hash,
            )
        except Http404:
            return Response({"error": "Movie not found"}, status=404)

        # Get progress
        progress = None
        try:
            progress_obj = Progress.objects.get(user=request.user, movie=movie)
            progress = {
                "time": progress_obj.time,
                "volume": progress_obj.volume,
                "speed": progress_obj.speed,
            }
        except Progress.DoesNotExist:
            progress = {"time": 0, "volume": 1, "speed": 1}

        # Check watchlist
        is_in_watchlist = WatchList.objects.filter(
            user=request.user, movie=movie
        ).exists()

        # Get subtitle
        subtitle_data = None
        if movie.subtitle:
            subtitle_data = {
                "id": movie.subtitle.id,
                "language": movie.subtitle.language,
                "label": movie.subtitle.label,
                "url": media_url(movie.subtitle.vtt.url)
                if movie.subtitle.vtt
                else None,
                "time_offset": movie.subtitle.time_offset or 0.0,
            }

        # Check if movie is in a playlist and get next/previous movies
        next_movie = None
        previous_movie = None
        playlist_info = None

        # Get all playlists that contain this movie
        # Only public playlists (user=None) OR user's own playlists
        playlists = movie.playlist_set.filter(Q(user=None) | Q(user=request.user), hidden=movie.hidden)
        if playlists.exists():
            # Use the first playlist (or could be extended to handle multiple)
            playlist = playlists.first()
            playlist_info = {
                "hash": playlist.hash,
                "name": playlist.name,
            }

            # Get all movies in the playlist, ordered by date (oldest to newest)
            playlist_movies = list(
                playlist.movies.filter(hidden=movie.hidden).order_by("date")
            )

            # Find current movie index
            try:
                current_index = playlist_movies.index(movie)

                # Get next movie
                if current_index < len(playlist_movies) - 1:
                    next_movie_obj = playlist_movies[current_index + 1]
                    next_movie = {
                        "hash": next_movie_obj.hash,
                        "title": next_movie_obj.title,
                        "cover": media_url(next_movie_obj.cover.url)
                        if next_movie_obj.cover
                        else None,
                        "date": next_movie_obj.date,
                    }

                # Get previous movie
                if current_index > 0:
                    prev_movie_obj = playlist_movies[current_index - 1]
                    previous_movie = {
                        "hash": prev_movie_obj.hash,
                        "title": prev_movie_obj.title,
                        "cover": media_url(prev_movie_obj.cover.url)
                        if prev_movie_obj.cover
                        else None,
                        "date": prev_movie_obj.date,
                    }
            except ValueError:
                pass

        # Prepare response
        data = {
            "hash": movie.hash,
            "title": movie.title,
            "description": movie.description,
            "tagline": movie.tagline
            if hasattr(movie, "tagline") and movie.tagline
            else None,
            "cover": media_url(movie.cover.url)
            if movie.cover
            else None,
            "backdrop": media_url(movie.backdrop.url)
            if hasattr(movie, "backdrop") and movie.backdrop
            else None,
            "media": media_url(movie.media.url)
            if movie.media
            else None,
            "date": movie.date,
            "duration": movie.duration,
            "width": movie.width,
            "height": movie.height,
            "tmdb_rating": movie.tmdb_rating
            if hasattr(movie, "tmdb_rating") and movie.tmdb_rating
            else None,
            "tmdb_votes": movie.tmdb_votes
            if hasattr(movie, "tmdb_votes") and movie.tmdb_votes
            else None,
            "tmdb_popularity": movie.tmdb_popularity
            if hasattr(movie, "tmdb_popularity") and movie.tmdb_popularity
            else None,
            "original_language": movie.original_language
            if hasattr(movie, "original_language") and movie.original_language
            else None,
            "keywords": movie.keywords,
            "budget": movie.budget
            if hasattr(movie, "budget") and movie.budget
            else None,
            "revenue": movie.revenue
            if hasattr(movie, "revenue") and movie.revenue
            else None,
            "genre": [
                {
                    "hash": g.hash,
                    "name": g.name,
                    "cover": g.cover.url if g.cover else None,
                }
                for g in movie.genre.all()
            ],
            "tag": [
                {
                    "hash": t.hash,
                    "name": t.name,
                    "cover": t.cover.url if t.cover else None,
                }
                for t in movie.tag.all()
            ],
            "subtitle": subtitle_data,
            "audio_tracks": [
                serialize_audio_track(track) for track in movie.audio_tracks.all()
            ],
            "progress": progress,
            "is_watchlist": is_in_watchlist,
            "next_movie": next_movie,
            "previous_movie": previous_movie,
            "playlist": playlist_info,
        }

        return Response(data)

    except Movie.DoesNotExist:
        return Response({"error": "Movie not found"}, status=404)


@extend_schema(
    summary="Save Player Progress",
    description="""
    Saves the current playback progress for a movie or episode.

    This endpoint allows the user to save their current position, volume, and playback speed.
    If a progress record already exists for this user and media, it will be updated.
    Otherwise, a new record will be created.

    **Required Fields:**
    - hash: The movie or episode hash
    - time: Current playback position in seconds

    **Optional Fields:**
    - volume: Volume level (0.0 to 1.0)
    - speed: Playback speed (e.g., 0.5, 1.0, 1.5, 2.0)

    Example usage:
    ```
    POST /movies/progress/
    Authorization: Bearer <access_token>
    Content-Type: application/json

    {
        "hash": "abc123",
        "time": 325.5,
        "volume": 0.8,
        "speed": 1.0
    }
    ```
    """,
    responses={
        200: OpenApiResponse(description="Progress saved successfully"),
        400: OpenApiResponse(description="Invalid request - missing required fields"),
        404: OpenApiResponse(description="Movie or episode not found"),
        401: OpenApiResponse(description="Unauthorized - Invalid or missing token"),
    },
    tags=["Movies"],
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def save_progress_view(request):
    """Save playback progress for a movie or episode"""
    from .models import Progress

    # Get request data
    item_hash = request.data.get("hash")
    time_value = request.data.get("time")
    volume_value = request.data.get("volume", 1.0)
    speed_value = request.data.get("speed", 1.0)

    # Validate required fields
    if not item_hash or time_value is None:
        return Response({"error": "hash and time are required"}, status=400)

    # Find movie or episode
    movie = Movie.objects.filter(hash=item_hash).first()
    episode = None

    if not movie:
        episode = Episode.objects.filter(hash=item_hash).first()
        if not episode:
            return Response({"error": "Movie or episode not found"}, status=404)

    # Write-path visibility rule: regular users may only reference
    # fully-public objects (404 so hidden existence does not leak).
    try:
        assert_can_reference(movie or episode, request.user)
    except Http404:
        return Response({"error": "Movie or episode not found"}, status=404)

    # Save or update progress
    if movie:
        progress, created = Progress.objects.get_or_create(
            user=request.user,
            movie=movie,
            defaults={
                "time": time_value,
                "volume": volume_value,
                "speed": speed_value,
            },
        )
        if not created:
            progress.time = time_value
            progress.volume = volume_value
            progress.speed = speed_value
            progress.save()

        completion_pct = (
            (float(time_value) / float(movie.duration)) * 100
            if movie.duration and float(movie.duration) > 0
            else 0
        )
        signal_type = "watch_completed" if completion_pct >= 90 else "watch_progress"
        track_interaction_signal(
            user=request.user,
            signal_type=signal_type,
            movie=movie,
            signal_value=min(max(completion_pct / 100, 0), 1),
            metadata={
                "time": float(time_value),
                "duration": float(movie.duration or 0),
                "completion_pct": round(completion_pct, 2),
                "source": "movies.progress",
            },
        )
    else:
        progress, created = Progress.objects.get_or_create(
            user=request.user,
            episode=episode,
            defaults={
                "time": time_value,
                "volume": volume_value,
                "speed": speed_value,
            },
        )
        if not created:
            progress.time = time_value
            progress.volume = volume_value
            progress.speed = speed_value
            progress.save()

        episode_duration = float(episode.duration or 0)
        completion_pct = (
            (float(time_value) / episode_duration) * 100 if episode_duration > 0 else 0
        )
        signal_type = "watch_completed" if completion_pct >= 90 else "watch_progress"
        track_interaction_signal(
            user=request.user,
            signal_type=signal_type,
            episode=episode,
            media=episode.season.media if episode and episode.season else None,
            signal_value=min(max(completion_pct / 100, 0), 1),
            metadata={
                "time": float(time_value),
                "duration": episode_duration,
                "completion_pct": round(completion_pct, 2),
                "source": "episodes.progress",
            },
        )

    invalidate_user_personalized_cache(request.user.id)

    return Response({"status": "success", "message": "Progress saved successfully"})


@extend_schema(
    summary="Adjust Subtitle Time Offset",
    description="""
    Adjusts the time offset for a subtitle (admin only).

    This endpoint allows superusers to fine-tune subtitle synchronization
    by adding a positive or negative time offset in seconds.

    **Required Fields:**
    - subtitle_id: The ID of the subtitle to adjust
    - time_offset: Time offset in seconds (can be positive or negative)

    Example usage:
    ```
    POST /subtitles/adjust-offset/
    Authorization: Bearer <access_token>
    Content-Type: application/json

    {
        "subtitle_id": 123,
        "time_offset": -2.5
    }
    ```
    """,
    responses={
        200: OpenApiResponse(description="Offset adjusted successfully"),
        400: OpenApiResponse(description="Invalid request"),
        403: OpenApiResponse(description="Forbidden - admin only"),
        404: OpenApiResponse(description="Subtitle not found"),
    },
    tags=["Subtitles"],
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def adjust_subtitle_offset_view(request):
    """Adjust subtitle time offset (admin only)"""
    from .models import Subtitle

    # Check if user is superuser
    if not request.user.is_superuser:
        return Response(
            {"error": "Only administrators can adjust subtitle offsets"}, status=403
        )

    # Get request data
    subtitle_id = request.data.get("subtitle_id")
    time_offset = request.data.get("time_offset")

    # Validate required fields
    if subtitle_id is None or time_offset is None:
        return Response(
            {"error": "subtitle_id and time_offset are required"}, status=400
        )

    # Find subtitle
    try:
        subtitle = Subtitle.objects.get(id=subtitle_id)
    except Subtitle.DoesNotExist:
        return Response({"error": "Subtitle not found"}, status=404)

    # Update offset
    subtitle.time_offset = float(time_offset)
    subtitle.save()

    return Response(
        {
            "status": "success",
            "message": "Subtitle offset adjusted successfully",
            "subtitle_id": subtitle.id,
            "time_offset": subtitle.time_offset,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_recently_added_view(request):
    """Return the last 10 recently added content (series/anime/courses)"""
    # Apply hidden filter
    queryset = apply_hidden_filter(Content.objects.all(), request)
    hidden_mode = resolve_hidden_mode(request)

    # Get last 10 content by creation date
    contents = queryset.order_by("-created_date")[:10]
    serializer = ContentSerializer(contents, many=True)
    data = serializer.data

    # Add first episode info for preview and media cover/backdrop
    for item in data:
        content = Content.objects.get(hash=item["hash"])
        # Navigate: Content -> Media -> Season -> Episode
        # Try all media until we find one with valid episodes
        for media in filter_visible(
            content.media_set.all(), hidden_mode=hidden_mode
        ).order_by("created_date"):
            # Add media cover and backdrop
            if media.cover:
                item["cover"] = (
                    media_url(media.cover.url)
                )
            if media.backdrop:
                item["backdrop"] = (
                    media_url(media.backdrop.url)
                )

            first_season = (
                filter_visible(media.season_set.all(), hidden_mode=hidden_mode)
                .order_by("number")
                .first()
            )
            if first_season:
                first_episode = (
                    filter_visible(
                        first_season.episode_set.all(), hidden_mode=hidden_mode
                    )
                    .order_by("number")
                    .first()
                )
                if first_episode and first_episode.media:
                    item["preview_episode"] = {
                        "hash": first_episode.hash,
                        "media": media_url(first_episode.media.url),
                        "cover": media_url(first_episode.cover.url)
                        if first_episode.cover
                        else None,
                        "duration": first_episode.duration,
                    }
                    break  # Found valid episode, stop looking

    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_detail_view(request, hash):
    """Get detailed information about a specific content"""
    try:
        content = get_visible_or_404(Content, request, hash=hash)
    except Http404:
        return Response({"error": "Content not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)
    visible_media = filter_visible(content.media_set.all(), hidden_mode=hidden_mode)

    serializer = ContentSerializer(content)
    data = serializer.data

    # Get first episode for preview (Content -> Media -> Season -> Episode)
    # Try all media until we find one with valid episodes
    for media in visible_media.order_by("created_date"):
        first_season = (
            filter_visible(media.season_set.all(), hidden_mode=hidden_mode)
            .order_by("number")
            .first()
        )
        if first_season:
            first_episode = (
                filter_visible(first_season.episode_set.all(), hidden_mode=hidden_mode)
                .order_by("number")
                .first()
            )
            if first_episode and first_episode.media:
                data["preview_episode"] = {
                    "hash": first_episode.hash,
                    "media": media_url(first_episode.media.url),
                    "cover": media_url(first_episode.cover.url)
                    if first_episode.cover
                    else None,
                    "duration": first_episode.duration,
                }
                break  # Found valid episode, stop looking

    # Get all genres from Media (not Episode) - only from visible media
    data["genres"] = []
    for media in visible_media:
        for genre in media.genre.all():
            if genre.hash not in [g["hash"] for g in data["genres"]]:
                data["genres"].append(
                    {
                        "hash": genre.hash,
                        "name": genre.name,
                        "cover": media_url(genre.cover.url)
                        if genre.cover
                        else None,
                    }
                )

    # Get all tags (cast) from Media first (TMDB enriched), then Episodes
    # (only from the visible chain - no hidden metadata leaks)
    data["tags"] = []
    for media in visible_media:
        # Get tags from Media (from TMDB enrichment)
        for tag in media.tag.all():
            if tag.hash not in [t["hash"] for t in data["tags"]]:
                data["tags"].append(
                    {
                        "hash": tag.hash,
                        "name": tag.name,
                        "cover": media_url(tag.cover.url)
                        if tag.cover
                        else None,
                    }
                )

        # Also get tags from Episodes (for backward compatibility)
        for season in filter_visible(media.season_set.all(), hidden_mode=hidden_mode):
            for episode in filter_visible(
                season.episode_set.all(), hidden_mode=hidden_mode
            ):
                for tag in episode.tag.all():
                    if tag.hash not in [t["hash"] for t in data["tags"]]:
                        data["tags"].append(
                            {
                                "hash": tag.hash,
                                "name": tag.name,
                                "cover": media_url(tag.cover.url)
                                if tag.cover
                                else None,
                            }
                        )

    # Add TMDB metadata from first media if available
    first_media = visible_media.first()
    if first_media:
        if first_media.tmdb_rating:
            data["tmdb_rating"] = first_media.tmdb_rating
        if first_media.tmdb_votes:
            data["tmdb_votes"] = first_media.tmdb_votes
        if first_media.tmdb_popularity:
            data["tmdb_popularity"] = first_media.tmdb_popularity
        if first_media.tagline:
            data["tagline"] = first_media.tagline
        if first_media.status:
            data["status"] = first_media.status
        if first_media.number_of_seasons:
            data["number_of_seasons"] = first_media.number_of_seasons
        if first_media.number_of_episodes:
            data["number_of_episodes"] = first_media.number_of_episodes

    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_continue_watching_view(request):
    """Return episodes user is currently watching from content series"""
    from .models import Progress

    # Get all progress for user (only episodes, not movies)
    progress_entries = (
        Progress.objects.filter(user=request.user, episode__isnull=False)
        .select_related("episode__season__media__content")
        .order_by("-modified_date")
    )

    # Apply hidden filter (strict per-mode semantics, whole parental chain)
    hidden_mode = resolve_hidden_mode(request)
    progress_entries = progress_entries.filter(
        episode__in=filter_visible(Episode.objects.all(), hidden_mode=hidden_mode)
    )

    # Build list of episodes with progress
    continue_watching = []
    seen_content_hashes = set()

    for progress in progress_entries[:10]:
        episode = progress.episode
        if not episode or not episode.season or not episode.season.media:
            continue

        content = episode.season.media.content

        # Only show one episode per content (most recent)
        if content.hash in seen_content_hashes:
            continue

        seen_content_hashes.add(content.hash)

        # Check progress percentage
        if episode.duration > 0:
            progress_percent = (progress.time / episode.duration) * 100
            if progress_percent >= 95:
                continue

        # Build item matching the Content structure
        item = {
            "hash": content.hash,
            "type": "content",
            "name": content.name,
            "cover": content.cover.url if content.cover else None,
            "created_date": content.created_date,
            "modified_date": content.modified_date,
            "preview_episode": {
                "hash": episode.hash,
                "media": media_url(episode.media.url),
                "cover": media_url(episode.cover.url)
                if episode.cover
                else None,
                "duration": episode.duration,
            },
            "progress": {
                "time": progress.time,
                "duration": episode.duration,
            },
        }
        continue_watching.append(item)

    return Response(continue_watching)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_recommended_view(request):
    """Return recommended content based on user's watching history"""
    from .models import Progress

    # Get user's watched content IDs
    watched_episodes = Progress.objects.filter(
        user=request.user, episode__isnull=False
    ).select_related("episode__season__media__content")

    watched_content_ids = set()
    watched_genres = []

    for progress in watched_episodes:
        if (
            progress.episode
            and progress.episode.season
            and progress.episode.season.media
        ):
            content = progress.episode.season.media.content
            watched_content_ids.add(content.id)
            # Collect genres from media
            for genre in progress.episode.season.media.genre.all():
                watched_genres.append(genre.id)

    # Get most common genres
    if watched_genres:
        from collections import Counter

        genre_counts = Counter(watched_genres)
        top_genres = [genre_id for genre_id, _ in genre_counts.most_common(3)]
    else:
        top_genres = []

    # Build recommendations
    queryset = apply_hidden_filter(Content.objects.all(), request)
    hidden_mode = resolve_hidden_mode(request)

    if top_genres:
        # Recommend based on genres
        queryset = queryset.filter(media__genre__id__in=top_genres).distinct()

    # Exclude already watched
    queryset = queryset.exclude(id__in=watched_content_ids)

    # Get 10 recommendations
    contents = queryset.order_by("-created_date")[:10]
    serializer = ContentSerializer(contents, many=True)
    data = serializer.data

    # Add first episode info for preview and media cover/backdrop
    for item in data:
        content = Content.objects.get(hash=item["hash"])
        # Try all media until we find one with valid episodes
        for media in filter_visible(
            content.media_set.all(), hidden_mode=hidden_mode
        ).order_by("created_date"):
            # Add media cover and backdrop
            if media.cover:
                item["cover"] = (
                    media_url(media.cover.url)
                )
            if media.backdrop:
                item["backdrop"] = (
                    media_url(media.backdrop.url)
                )

            first_season = (
                filter_visible(media.season_set.all(), hidden_mode=hidden_mode)
                .order_by("number")
                .first()
            )
            if first_season:
                first_episode = (
                    filter_visible(
                        first_season.episode_set.all(), hidden_mode=hidden_mode
                    )
                    .order_by("number")
                    .first()
                )
                if first_episode and first_episode.media:
                    item["preview_episode"] = {
                        "hash": first_episode.hash,
                        "media": media_url(first_episode.media.url),
                        "cover": media_url(first_episode.cover.url)
                        if first_episode.cover
                        else None,
                        "duration": first_episode.duration,
                    }
                    break  # Found valid episode, stop looking

    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_media_list_view(request, hash):
    """Return all media (series) for a specific content"""
    try:
        content = get_visible_or_404(Content, request, hash=hash)
    except Http404:
        return Response({"error": "Content not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    # Get all media for this content
    medias = filter_visible(content.media_set.all(), hidden_mode=hidden_mode).order_by(
        "-created_date"
    )[:10]
    serializer = MediaSerializer(medias, many=True, context={"request": request})
    data = serializer.data

    # Add first episode info for each media + calculate total duration + seasons count
    for item in data:
        media = Media.objects.get(hash=item["hash"])

        # Count seasons
        seasons_count = filter_visible(
            media.season_set.all(), hidden_mode=hidden_mode
        ).count()
        item["seasons"] = seasons_count

        # Get first episode (ordered by season number, then episode number)
        first_season = (
            filter_visible(media.season_set.all(), hidden_mode=hidden_mode)
            .order_by("number")
            .first()
        )
        if first_season:
            first_episode = (
                filter_visible(first_season.episode_set.all(), hidden_mode=hidden_mode)
                .order_by("number")
                .first()
            )
            if first_episode and first_episode.media:
                item["preview_episode"] = {
                    "hash": first_episode.hash,
                    "media": media_url(first_episode.media.url),
                    "cover": media_url(first_episode.cover.url)
                    if first_episode.cover
                    else None,
                    "duration": first_episode.duration,
                }

        # Calculate total duration (sum of all episodes)
        total_duration = 0
        for season in filter_visible(media.season_set.all(), hidden_mode=hidden_mode):
            for episode in filter_visible(
                season.episode_set.all(), hidden_mode=hidden_mode
            ):
                total_duration += episode.duration
        item["duration"] = total_duration

        # Cover and backdrop URLs are already handled by MediaSerializer
        # No need to fix URLs or override backdrop

    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_list_paginated_view(request):
    """Return all contents paginated"""
    from django.core.paginator import Paginator

    page_number = int(request.query_params.get("page", 1))
    page_size = int(request.query_params.get("page_size", 20))

    # Get all contents
    queryset = apply_hidden_filter(Content.objects.all(), request)
    ordering = resolve_ordering(
        request,
        allowed={
            "name",
            "-name",
            "created_date",
            "-created_date",
        },
        default="-created_date",
    )
    queryset = queryset.order_by(ordering)
    hidden_mode = resolve_hidden_mode(request)

    # Paginate
    paginator = Paginator(queryset, page_size)
    page_obj = paginator.get_page(page_number)

    # Serialize
    serializer = ContentSerializer(page_obj.object_list, many=True)
    data = serializer.data

    # Add first episode info for preview and media cover/backdrop
    for item in data:
        content = Content.objects.get(hash=item["hash"])
        # Try all media until we find one with valid episodes
        for media in filter_visible(
            content.media_set.all(), hidden_mode=hidden_mode
        ).order_by("created_date"):
            # Add media cover and backdrop
            if media.cover:
                item["cover"] = (
                    media_url(media.cover.url)
                )
            if media.backdrop:
                item["backdrop"] = (
                    media_url(media.backdrop.url)
                )

            first_season = (
                filter_visible(media.season_set.all(), hidden_mode=hidden_mode)
                .order_by("number")
                .first()
            )
            if first_season:
                first_episode = (
                    filter_visible(
                        first_season.episode_set.all(), hidden_mode=hidden_mode
                    )
                    .order_by("number")
                    .first()
                )
                if first_episode and first_episode.media:
                    item["preview_episode"] = {
                        "hash": first_episode.hash,
                        "media": media_url(first_episode.media.url),
                        "cover": media_url(first_episode.cover.url)
                        if first_episode.cover
                        else None,
                        "duration": first_episode.duration,
                    }
                    break  # Found valid episode, stop looking

    return Response(
        {
            "results": data,
            "count": paginator.count,
            "page": page_number,
            "page_size": page_size,
            "total_pages": paginator.num_pages,
            "has_next": page_obj.has_next(),
            "has_previous": page_obj.has_previous(),
        }
    )


def _series_totals(shows, hidden_mode):
    """Count visible seasons and sum visible episodes independently, including empty seasons."""
    seasons = filter_visible(Season.objects.filter(media__in=shows), hidden_mode=hidden_mode)
    episodes = filter_visible(Episode.objects.filter(season__media__in=shows), hidden_mode=hidden_mode)
    return (
        dict(seasons.order_by().values("media_id").annotate(n=Count("pk")).values_list("media_id", "n")),
        dict(episodes.order_by().values("season__media_id").annotate(
            seconds=Sum("duration")).values_list("season__media_id", "seconds")),
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_media_list_paginated_view(request, hash):
    """Return all media (series) for a specific content, paginated"""
    from django.core.paginator import Paginator

    try:
        content = get_visible_or_404(Content, request, hash=hash)
    except Http404:
        return Response({"error": "Content not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    page_number = int(request.query_params.get("page", 1))
    page_size = int(request.query_params.get("page_size", 20))

    # Get all media for this content
    ordering = resolve_ordering(
        request,
        allowed={
            "name",
            "-name",
            "date",
            "-date",
            "created_date",
            "-created_date",
        },
        default="-created_date",
    )
    episodes = filter_visible(Episode.objects.all(), hidden_mode=hidden_mode)
    first = episodes.filter(season__media_id=OuterRef("pk"), media__gt="").order_by(
        "season__number", "number", "pk"
    )
    queryset = filter_visible(content.media_set.all(), hidden_mode=hidden_mode).select_related(
        "content"
    ).prefetch_related(
        Prefetch("genre", filter_visible(Genre.objects.all(), request)),
        Prefetch("tag", filter_visible(Tag.objects.all(), request)),
    ).annotate(
        pilot=Subquery(first.values("pk")[:1]),
        viewer_saved=Exists(WatchList.objects.filter(user=request.user, media_id=OuterRef("pk"))),
    ).order_by(ordering, "pk")
    paginator = Paginator(queryset, page_size)
    page_obj = paginator.get_page(page_number)
    shows = list(page_obj.object_list)
    data = MediaSerializer(shows, many=True, context={"request": request}).data
    pilots = Episode.objects.in_bulk([show.pilot for show in shows if show.pilot])
    seasons, durations = _series_totals(shows, hidden_mode)
    for item, show in zip(data, shows):
        item["title"] = show.name
        item["duration"] = durations.get(show.pk, 0)
        item["seasons"] = seasons.get(show.pk, 0)
        episode = pilots.get(show.pilot)
        if episode:
            item["preview_episode"] = {
                "hash": episode.hash,
                "media": media_url(episode.media.url),
                "cover": media_url(episode.cover.url) if episode.cover else None,
                "duration": episode.duration,
            }

    return Response(
        {
            "results": data,
            "count": paginator.count,
            "page": page_number,
            "page_size": page_size,
            "total_pages": paginator.num_pages,
            "has_next": page_obj.has_next(),
            "has_previous": page_obj.has_previous(),
            "content": {
                "hash": content.hash,
                "name": content.name,
                "cover": media_url(content.cover.url)
                if content.cover
                else None,
            },
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_media_continue_watching_view(request, hash):
    """Return episodes user is watching from this specific content"""
    from .models import Progress

    try:
        content = get_visible_or_404(Content, request, hash=hash)
    except Http404:
        return Response({"error": "Content not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    # Get progress for episodes in this content
    progress_entries = (
        Progress.objects.filter(
            user=request.user,
            episode__isnull=False,
            episode__season__media__content=content,
        )
        .select_related("episode__season__media")
        .order_by("-modified_date")
    )

    # Apply hidden filter (strict per-mode semantics, whole parental chain -
    # superusers no longer see hidden and public mixed together)
    progress_entries = progress_entries.filter(
        episode__in=filter_visible(Episode.objects.all(), hidden_mode=hidden_mode)
    )

    # Build list of media with progress
    continue_watching = []
    seen_media_hashes = set()

    recent = list(progress_entries[:10])
    seasons, durations = _series_totals([p.episode.season.media for p in recent], hidden_mode)
    for progress in recent:
        episode = progress.episode
        if not episode or not episode.season:
            continue

        media = episode.season.media

        # Only show one episode per media (most recent)
        if media.hash in seen_media_hashes:
            continue

        seen_media_hashes.add(media.hash)

        # Check progress percentage
        if episode.duration > 0:
            progress_percent = (progress.time / episode.duration) * 100
            if progress_percent >= 95:
                continue

        seasons_count = seasons.get(media.pk, 0)
        total_duration = durations.get(media.pk, 0)

        # Build item
        cover_url = (
            media_url(media.cover.url)
            if media.cover
            else None
        )
        item = {
            "hash": media.hash,
            "type": "media",
            "name": media.name,
            "cover": cover_url,
            "backdrop": cover_url,
            "date": media.date,
            "created_date": media.created_date,
            "duration": total_duration,
            "seasons": seasons_count,
            "preview_episode": {
                "hash": episode.hash,
                "media": media_url(episode.media.url),
                "cover": media_url(episode.cover.url)
                if episode.cover
                else None,
                "duration": episode.duration,
            },
            "progress": {
                "time": progress.time,
                "duration": episode.duration,
            },
        }
        continue_watching.append(item)

    return Response(continue_watching)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def content_media_recommended_view(request, hash):
    """Return recommended media from this content based on genres"""
    from .models import Progress

    try:
        content = get_visible_or_404(Content, request, hash=hash)
    except Http404:
        return Response({"error": "Content not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    # Special handling for Series content (has more data)
    SERIES_CONTENT_HASH = settings.CONTENT_HASH_TVSHOWS
    is_series_content = hash == SERIES_CONTENT_HASH if SERIES_CONTENT_HASH else content.name == "TV Shows"

    # Get user's watched media IDs from this content
    watched_episodes = Progress.objects.filter(
        user=request.user,
        episode__isnull=False,
        episode__season__media__content=content,
    ).select_related("episode__season__media")

    watched_media_ids = set()
    watched_genres = []

    for progress in watched_episodes:
        if progress.episode and progress.episode.season:
            media = progress.episode.season.media
            watched_media_ids.add(media.id)
            # Collect genres
            for genre in media.genre.all():
                watched_genres.append(genre.id)

    # Get most common genres
    if watched_genres:
        from collections import Counter

        genre_counts = Counter(watched_genres)
        top_genres = [genre_id for genre_id, _ in genre_counts.most_common(3)]
    else:
        top_genres = []

    # Build recommendations from this content's media
    queryset = filter_visible(content.media_set.all(), hidden_mode=hidden_mode)

    if is_series_content:
        # For Series content, use richer recommendation logic
        if top_genres:
            # Filter by genres - users usually like similar genres
            queryset = queryset.filter(genre__id__in=top_genres).distinct()

        # Order by date to show newer content first
        # Could also add: number of seasons, total episodes, popularity metrics
        queryset = queryset.order_by("-date", "-created_date")
    else:
        # Default logic for other contents
        if top_genres:
            queryset = queryset.filter(genre__id__in=top_genres).distinct()
        queryset = queryset.order_by("-created_date")

    # Exclude already watched
    queryset = queryset.exclude(id__in=watched_media_ids)

    # Get 10 recommendations
    medias = queryset[:10]
    serializer = MediaSerializer(medias, many=True, context={"request": request})
    data = serializer.data

    # Add first episode info and calculate total duration + seasons count
    for item in data:
        media = Media.objects.get(hash=item["hash"])

        # Calculate total duration (sum of all episodes) and count seasons
        total_duration = 0
        seasons_count = 0
        for season in filter_visible(media.season_set.all(), hidden_mode=hidden_mode):
            seasons_count += 1
            for episode in filter_visible(
                season.episode_set.all(), hidden_mode=hidden_mode
            ):
                total_duration += episode.duration

        item["duration"] = total_duration
        item["seasons"] = seasons_count

        first_season = (
            filter_visible(media.season_set.all(), hidden_mode=hidden_mode)
            .order_by("number")
            .first()
        )
        if first_season:
            first_episode = (
                filter_visible(first_season.episode_set.all(), hidden_mode=hidden_mode)
                .order_by("number")
                .first()
            )
            if first_episode and first_episode.media:
                item["preview_episode"] = {
                    "hash": first_episode.hash,
                    "media": media_url(first_episode.media.url),
                    "cover": media_url(first_episode.cover.url)
                    if first_episode.cover
                    else None,
                    "duration": first_episode.duration,
                }

        # Cover and backdrop URLs are already handled by MediaSerializer
        # No need to fix URLs or override backdrop

    return Response(data)


def _media_resume_payload(user, media, hidden_mode):
    visible_episodes = filter_visible(
        Episode.objects.filter(season__media=media), hidden_mode=hidden_mode
    )
    progress_entries = (
        Progress.objects.filter(
            user=user,
            episode__in=visible_episodes,
            episode__isnull=False,
            time__gt=0,
        )
        .select_related("episode__season")
        .order_by("-modified_date")
    )

    for progress in progress_entries:
        episode = progress.episode
        duration = episode.duration or 0
        if duration and (progress.time or 0) / duration >= 0.95:
            continue
        if not episode.media:
            continue
        return {
            "episode_hash": episode.hash,
            "episode_title": episode.title,
            "season_number": episode.season.number,
            "episode_number": episode.number,
            "current_time": progress.time or 0,
            "duration": duration,
            "progress": ((progress.time or 0) / duration * 100)
            if duration
            else 0,
        }
    return None


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def media_detail_view(request, hash):
    """Return media details"""
    try:
        media = get_visible_or_404(Media, request, hash=hash)
    except Http404:
        return Response({"error": "Media not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    serializer = MediaSerializer(media, context={"request": request})
    data = serializer.data

    # Calculate total duration and count seasons
    total_duration = 0
    seasons_count = 0
    for season in filter_visible(media.season_set.all(), hidden_mode=hidden_mode):
        seasons_count += 1
        for episode in filter_visible(
            season.episode_set.all(), hidden_mode=hidden_mode
        ):
            total_duration += episode.duration

    data["duration"] = total_duration
    data["seasons"] = seasons_count
    data["continue_watching"] = _media_resume_payload(
        request.user, media, hidden_mode
    )

    # Cover and backdrop URLs are already handled by serializer methods
    # If no backdrop exists, use cover as fallback
    if not data.get("backdrop") and data.get("cover"):
        data["backdrop"] = data.get("cover")

    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def media_seasons_view(request, hash):
    """Return all seasons for a media"""
    try:
        media = get_visible_or_404(Media, request, hash=hash)
    except Http404:
        return Response({"error": "Media not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    seasons = filter_visible(media.season_set.all(), hidden_mode=hidden_mode).order_by(
        "number"
    )
    serializer = SeasonSerializer(seasons, many=True)
    data = serializer.data

    # Simplify - remove nested media object
    for item in data:
        item.pop("media", None)
        # Rename title to name for consistency
        item["name"] = item.pop("title", f"Season {item['number']}")

        # If season has no cover, use media cover as fallback
        if not item.get("cover") and media.cover:
            item["cover"] = (
                media_url(media.cover.url)
            )

    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def media_season_episodes_view(request, hash, season_number):
    """Return all episodes for a specific season of a media"""
    try:
        media = get_visible_or_404(Media, request, hash=hash)
    except Http404:
        return Response({"error": "Media not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    season = (
        filter_visible(media.season_set.all(), hidden_mode=hidden_mode)
        .filter(number=season_number)
        .first()
    )
    if season is None:
        return Response({"error": "Season not found"}, status=404)

    episodes_qs = filter_visible(
        season.episode_set.all(), hidden_mode=hidden_mode
    ).order_by("number")
    serializer = EpisodeSerializer(episodes_qs, many=True)
    data = serializer.data

    # Process each episode
    for idx, episode_data in enumerate(data):
        episode_obj = episodes_qs[idx]

        # Fix cover URL
        if episode_data.get("cover"):
            cover_url = episode_data["cover"]
            if not cover_url.startswith("https://"):
                episode_data["cover"] = (
                    media_url(cover_url)
                )

        # Add progress for this user
        try:
            progress = Progress.objects.get(user=request.user, episode=episode_obj)
            episode_data["progress"] = (
                (progress.time / episode_data["duration"] * 100)
                if episode_data["duration"] > 0
                else 0
            )
            episode_data["current_time"] = progress.time
        except Progress.DoesNotExist:
            episode_data["progress"] = 0
            episode_data["current_time"] = 0

        # Remove nested season object
        episode_data.pop("season", None)

    return Response(data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def episode_detail_view(request, hash):
    """Return episode details for player"""
    try:
        episode = get_visible_or_404(
            Episode.objects.select_related(
                "season", "season__media", "season__media__content", "subtitle"
            ).prefetch_related("audio_tracks", "season__media__genre"),
            request,
            hash=hash,
        )
    except Http404:
        return Response({"error": "Episode not found"}, status=404)

    hidden_mode = resolve_hidden_mode(request)

    # Get media and season
    season = episode.season
    media = season.media

    # Serialize episode
    serializer = EpisodeSerializer(episode)
    data = serializer.data

    # Cover and media URLs are already fixed by the serializer

    # Add season info
    data["season"] = {
        "hash": season.hash,
        "number": season.number,
        "name": season.title or f"Season {season.number}",
    }

    # Add media info with genres
    genres_data = []
    for genre in media.genre.all():
        genre_data = {"hash": genre.hash, "name": genre.name}
        if genre.cover:
            genre_data["cover"] = (
                media_url(genre.cover.url)
            )
        genres_data.append(genre_data)

    media_cover = media.cover.url if media.cover else ""
    if media_cover and not media_cover.startswith("https://"):
        media_cover = media_url(media_cover)

    data["media_info"] = {
        "hash": media.hash,
        "name": media.name,
        "cover": media_cover,
        "backdrop": media_cover,  # Use cover as backdrop
        "genre": genres_data,
    }

    # Add progress for this user
    try:
        progress = Progress.objects.get(user=request.user, episode=episode)
        data["progress"] = {
            "time": progress.time,
            "volume": progress.volume or 1.0,
            "speed": progress.speed or 1.0,
        }
    except Progress.DoesNotExist:
        data["progress"] = {"time": 0, "volume": 1.0, "speed": 1.0}

    # Fix subtitle URL if exists
    if data.get("subtitle") and data["subtitle"].get("url"):
        subtitle_url = data["subtitle"]["url"]
        if not subtitle_url.startswith("https://"):
            data["subtitle"]["url"] = (
                media_url(subtitle_url)
            )

    # Find previous episode (neighbors respect the current visibility mode:
    # public mode -> public neighbors; hidden mode -> effectively-hidden ones)
    previous_episode = None
    prev_ep = (
        filter_visible(
            season.episode_set.filter(number__lt=episode.number),
            hidden_mode=hidden_mode,
        )
        .order_by("-number")
        .first()
    )
    if not prev_ep:
        # Try previous season's last episode
        prev_season = (
            filter_visible(
                media.season_set.filter(number__lt=season.number),
                hidden_mode=hidden_mode,
            )
            .order_by("-number")
            .first()
        )
        if prev_season:
            prev_ep = (
                filter_visible(prev_season.episode_set.all(), hidden_mode=hidden_mode)
                .order_by("-number")
                .first()
            )

    if prev_ep:
        prev_cover = prev_ep.cover.url if prev_ep.cover else ""
        if prev_cover and not prev_cover.startswith("https://"):
            prev_cover = media_url(prev_cover)
        previous_episode = {
            "hash": prev_ep.hash,
            "title": prev_ep.title,
            "number": prev_ep.number,
            "season_number": prev_ep.season.number,
            "cover": prev_cover,
        }

    # Find next episode
    next_episode = None
    next_ep = (
        filter_visible(
            season.episode_set.filter(number__gt=episode.number),
            hidden_mode=hidden_mode,
        )
        .order_by("number")
        .first()
    )
    if not next_ep:
        # Try next season's first episode
        next_season = (
            filter_visible(
                media.season_set.filter(number__gt=season.number),
                hidden_mode=hidden_mode,
            )
            .order_by("number")
            .first()
        )
        if next_season:
            next_ep = (
                filter_visible(next_season.episode_set.all(), hidden_mode=hidden_mode)
                .order_by("number")
                .first()
            )

    if next_ep:
        next_cover = next_ep.cover.url if next_ep.cover else ""
        if next_cover and not next_cover.startswith("https://"):
            next_cover = media_url(next_cover)
        next_episode = {
            "hash": next_ep.hash,
            "title": next_ep.title,
            "number": next_ep.number,
            "season_number": next_ep.season.number,
            "cover": next_cover,
        }

    data["previous_episode"] = previous_episode
    data["next_episode"] = next_episode

    return Response(data)


@extend_schema(
    summary="Get User's Watchlist",
    description="""
    Returns all movies and episodes in the user's watchlist.

    Results respect the hidden mode:
    - Regular users only see public content (hidden=false)
    - Superusers can see hidden content by adding ?hidden=true

    Returns paginated results with both movies and episodes combined,
    sorted by creation date (most recently added first).
    """,
    parameters=[
        OpenApiParameter(
            name="hidden",
            type=bool,
            location=OpenApiParameter.QUERY,
            description="Superusers can use this to view hidden content in watchlist.",
            required=False,
        ),
    ],
    responses={
        200: OpenApiResponse(description="Success"),
        401: OpenApiResponse(description="Unauthorized"),
    },
    tags=["Watchlist"],
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def watchlist_view(request):
    """Return user's watchlist with movies, episodes and series."""
    from django.core.paginator import Paginator

    from .models import WatchList

    # Get hidden mode parameter
    hidden_mode = resolve_hidden_mode(request)

    # Get all watchlist items for this user
    watchlist_items = (
        WatchList.objects.filter(user=request.user)
        .select_related(
            "movie",
            "media",
            "media__content",
            "episode",
            "episode__season",
            "episode__season__media",
            "episode__season__media__content",
        )
        .order_by("-created_date")
    )

    kind = request.query_params.get("type")
    if kind in {"movie", "episode", "media"}:
        watchlist_items = watchlist_items.filter(**{f"{kind}__isnull": False})
    from django.db.models import Sum
    durations = dict(filter_visible(Episode.objects.filter(
        season__media_id__in=watchlist_items.values("media_id")
    ), hidden_mode=hidden_mode).order_by().values("season__media_id").annotate(
        seconds=Sum("duration")
    ).values_list("season__media_id", "seconds"))
    results = []

    for item in watchlist_items:
        if item.movie:
            # Filter by hidden mode
            if item.movie.hidden != hidden_mode:
                continue

            # Build movie data
            movie_data = {
                "hash": item.movie.hash,
                "title": item.movie.title,
                "description": item.movie.description,
                "cover": media_url(item.movie.cover.url)
                if item.movie.cover
                else None,
                "thumbnail": media_url(item.movie.cover.url)
                if item.movie.cover
                else None,
                "date": item.movie.date,
                "year": item.movie.date.year if item.movie.date else None,
                "duration": item.movie.duration,
                "type": "movie",
                "is_watchlist": True,
                "backdrop": media_url(item.movie.backdrop.url) if item.movie.backdrop else None,
                "tmdb_rating": item.movie.tmdb_rating,
                "video_url": media_url(item.movie.media.url)
                if item.movie.media
                else None,
            }
            results.append(movie_data)

        elif item.episode:
            # Filter by hidden mode
            if not is_visible(item.episode, hidden_mode=hidden_mode):
                continue

            # Build episode data
            episode_data = {
                "hash": item.episode.hash,
                "title": item.episode.title,
                "description": item.episode.description,
                "cover": media_url(item.episode.cover.url)
                if item.episode.cover
                else None,
                "thumbnail": media_url(item.episode.cover.url)
                if item.episode.cover
                else None,
                "date": item.episode.date,
                "year": item.episode.date.year if item.episode.date else None,
                "duration": item.episode.duration,
                "type": "episode",
                "series": item.episode.season.media.name,
                "video_url": media_url(item.episode.media.url) if item.episode.media else None,
                "backdrop": media_url(item.episode.season.media.backdrop.url)
                if item.episode.season.media.backdrop else None,
                "season": item.episode.season.number,
                "episode": item.episode.number,
                "is_watchlist": True,
            }
            results.append(episode_data)

        elif item.media:
            if not is_visible(item.media, hidden_mode=hidden_mode):
                continue

            total_duration = durations.get(item.media_id, 0)
            media_data = {
                "hash": item.media.hash,
                "title": item.media.name,
                "name": item.media.name,
                "description": item.media.description,
                "cover": media_url(item.media.cover.url)
                if item.media.cover
                else None,
                "backdrop": media_url(item.media.backdrop.url)
                if item.media.backdrop
                else None,
                "thumbnail": media_url(item.media.cover.url)
                if item.media.cover
                else None,
                "date": item.media.date,
                "year": item.media.date.year if item.media.date else None,
                "duration": total_duration,
                "type": "media",
                "is_watchlist": True,
            }
            results.append(media_data)

    # Optional re-ordering of the merged movie+episode list. Default keeps
    # the historical "most recently added first" (WatchList.created_date).
    ordering = resolve_ordering(
        request,
        allowed={
            "title",
            "-title",
            "date",
            "-date",
            "duration",
            "-duration",
        },
        default="",
    )
    results = sort_serialized_results(
        results,
        ordering,
        field_map={
            "title": "title",
            "-title": "title",
            "date": "date",
            "-date": "date",
            "duration": "duration",
            "-duration": "duration",
        },
    )

    # Paginate results
    page_size = int(request.query_params.get("page_size", 20))
    page_size = min(page_size, 100)  # Max 100 items per page

    paginator = Paginator(results, page_size)
    page_number = int(request.query_params.get("page", 1))
    page_obj = paginator.get_page(page_number)

    return Response(
        {
            "count": paginator.count,
            "next": page_obj.next_page_number() if page_obj.has_next() else None,
            "previous": page_obj.previous_page_number()
            if page_obj.has_previous()
            else None,
            "results": list(page_obj),
        }
    )


def _build_ai_subtitle_track_query(content_type: str, target):
    if content_type == "movie":
        return {"movie": target}
    return {"episode": target}


def _serialize_ai_subtitle_track(
    *,
    track: AISubtitleTrack | None,
    language: str,
    duration: float,
    status_override: str | None = None,
    task_id: str | None = None,
):
    if track is None:
        return {
            "status": status_override or "pending",
            "track_status": "pending",
            "track_id": None,
            "progress": 0,
            "language": language,
            "source_type": None,
            "cues": [],
            "error": "",
            "total_chunks": 0,
            "processed_chunks": 0,
            "duration": duration,
            "task_id": task_id,
        }

    return {
        "status": status_override or track.status,
        "track_status": track.status,
        "track_id": track.id,
        "progress": track.progress,
        "language": track.language,
        "source_type": track.source_type,
        "cues": track.cues or [],
        "error": track.error_message or "",
        "total_chunks": track.total_chunks,
        "processed_chunks": track.processed_chunks,
        "duration": track.duration or duration,
        "task_id": task_id,
    }


def _resolve_target_or_404(content_type: str, content_hash: str):
    if content_type == "movie":
        try:
            return Movie.objects.get(hash=content_hash)
        except Movie.DoesNotExist:
            return None
    try:
        return Episode.objects.get(hash=content_hash)
    except Episode.DoesNotExist:
        return None


def _migrate_legacy_movie_track_if_needed(movie: Movie, language: str):
    try:
        legacy = movie.subtitle_realtime
    except SubtitleRealtime.DoesNotExist:
        return None

    legacy_language = (legacy.language or "pt").strip().lower()[:2]
    if legacy_language != language:
        return None

    track, _ = AISubtitleTrack.objects.get_or_create(
        movie=movie,
        language=language,
        defaults={
            "content_type": "movie",
            "content_hash": movie.hash,
            "status": legacy.status,
            "progress": legacy.progress,
            "error_message": legacy.error_message or "",
            "duration": legacy.duration or movie.duration or 0.0,
            "total_chunks": legacy.total_chunks,
            "processed_chunks": legacy.processed_chunks,
            "cues": legacy.cues or [],
            "source_type": "ai_generated",
            "provider": "openai",
            "model": "whisper-1",
            "version": "legacy_v1",
            "started_at": legacy.created_date,
            "finished_at": legacy.updated_date if legacy.status == "completed" else None,
        },
    )
    return track


def _handle_realtime_subtitle_request(request, content_type: str, content_hash: str):
    try:
        language = validate_subtitle_language(
            request.query_params.get("language") or request.data.get("language")
        )
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)

    target = _resolve_target_or_404(content_type, content_hash)
    if target is None:
        return Response({"error": f"{content_type.capitalize()} not found"}, status=404)

    # Visibility enforcement (404 in both cases so existence never leaks):
    # GET follows the request's mode; POST follows the write-reference rule.
    if request.method == "GET":
        if not is_visible(target, request=request):
            return Response(
                {"error": f"{content_type.capitalize()} not found"}, status=404
            )
    else:
        try:
            assert_can_reference(target, request.user)
        except Http404:
            return Response(
                {"error": f"{content_type.capitalize()} not found"}, status=404
            )

    track_query = _build_ai_subtitle_track_query(content_type, target)
    duration = float(getattr(target, "duration", 0) or 0)

    if request.method == "GET":
        track = (
            AISubtitleTrack.objects.filter(language=language, **track_query)
            .order_by("-updated_date")
            .first()
        )
        if track is None and content_type == "movie":
            track = _migrate_legacy_movie_track_if_needed(target, language)

        payload = _serialize_ai_subtitle_track(
            track=track, language=language, duration=duration,
            status_override=track.status if track else "pending",
        )
        if request.user.is_superuser:
            cap = settings.AI_SUBTITLE_MAX_MINUTES
            payload["reuse_available"] = bool(resolve_subtitle_for_language(target, language))
            payload["generation_available"] = bool(
                settings.AI_SUBTITLE_GENERATION_ENABLED and settings.OPENAI_API_KEY
                and (not cap or 0 < duration <= cap * 60)
            )
        return Response(payload)

    if not request.user.is_superuser:
        return Response(
            {
                "error": "Only administrators can trigger AI subtitle generation"
            },
            status=403,
        )

    # Reuse existing subtitle before dispatching AI generation.
    existing_subtitle = resolve_subtitle_for_language(target, language)
    if existing_subtitle:
        try:
            cues, _ = build_track_payload_from_existing_subtitle(existing_subtitle)
        except Exception as exc:
            return Response(
                {
                    "error": (
                        "Failed to reuse existing subtitle "
                        f"for language '{language}': {str(exc)}"
                    )
                },
                status=500,
            )

        with transaction.atomic():
            track, _ = AISubtitleTrack.objects.select_for_update().get_or_create(
                language=language,
                defaults={
                    "status": "completed",
                    "progress": 100,
                    "duration": duration,
                    "source_type": "existing_subtitle",
                    "provider": "existing_subtitle",
                    "model": "local_parse",
                    "version": "v2",
                    "started_at": timezone.now(),
                    "finished_at": timezone.now(),
                    "cues": cues,
                    **_build_ai_subtitle_track_query(content_type, target),
                },
                **_build_ai_subtitle_track_query(content_type, target),
            )
            if track.status != "completed" or track.source_type != "existing_subtitle":
                track.status = "completed"
                track.progress = 100
                track.error_message = ""
                track.duration = duration
                track.source_type = "existing_subtitle"
                track.provider = "existing_subtitle"
                track.model = "local_parse"
                track.version = "v2"
                track.cues = cues
                track.total_chunks = 0
                track.processed_chunks = 0
                track.started_at = track.started_at or timezone.now()
                track.finished_at = timezone.now()
                track.save()

        return Response(
            _serialize_ai_subtitle_track(
                track=track,
                language=language,
                duration=duration,
                status_override="reused_existing",
            )
        )

    track = (
        AISubtitleTrack.objects.filter(language=language, **track_query)
        .order_by("-updated_date")
        .first()
    )
    if track and track.status in {"processing", "pending"}:
        status_override = "already_processing" if track.status == "processing" else "queued"
        return Response(
            _serialize_ai_subtitle_track(
                track=track,
                language=language,
                duration=duration,
                status_override=status_override,
            )
        )
    if track and track.status == "completed":
        status_override = (
            "reused_existing"
            if track.source_type == "existing_subtitle"
            else "completed"
        )
        return Response(
            _serialize_ai_subtitle_track(
                track=track,
                language=language,
                duration=duration,
                status_override=status_override,
            )
        )

    # Existing tracks and local VTT parsing never consume the transcription budget.
    if request.data.get("reuse_only"):
        return Response({"error": "Existing track no longer available."}, status=409)
    if not settings.AI_SUBTITLE_GENERATION_ENABLED:
        return Response({"error": "Transcription is disabled in this environment."}, status=503)
    cap = settings.AI_SUBTITLE_MAX_MINUTES
    if cap and (duration <= 0 or duration > cap * 60):
        return Response({"error": "Outside the transcription time budget."}, status=422)

    from core.tasks import AI_SUBTITLE_MODEL, generate_ai_subtitle_track

    with transaction.atomic():
        track, created = AISubtitleTrack.objects.select_for_update().get_or_create(
            language=language, **track_query,
            defaults={"status": "pending", "progress": 0, "duration": duration,
                      "source_type": "ai_generated", "provider": "openai",
                      "model": AI_SUBTITLE_MODEL, "version": "v2"},
        )
        if not created and track.status != "failed":
            return Response(_serialize_ai_subtitle_track(
                track=track, language=language, duration=duration,
                status_override="queued" if track.status == "pending" else track.status,
            ))
        track.status = "pending"
        track.error_message = ""
        track.save(update_fields=["status", "error_message", "updated_date"])

    try:
        task = generate_ai_subtitle_track.apply_async(
            kwargs={"content_type": content_type, "content_hash": target.hash, "language": language},
            queue="subtitles_ai",
        )
    except Exception:
        AISubtitleTrack.objects.filter(pk=track.pk, status="pending").update(
            status="failed", error_message="Queue unavailable", updated_date=timezone.now(),
        )
        return Response({"error": "Subtitle queue unavailable."}, status=503)

    return Response(
        _serialize_ai_subtitle_track(
            track=track,
            language=language,
            duration=duration,
            status_override="queued",
            task_id=str(task.id),
        )
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def movie_realtime_subtitle_status(request, hash):
    """GET status / POST dispatch for movie AI subtitles."""
    return _handle_realtime_subtitle_request(request, "movie", hash)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def episode_realtime_subtitle_status(request, hash):
    """GET status / POST dispatch for episode AI subtitles."""
    return _handle_realtime_subtitle_request(request, "episode", hash)


class PhotoCollectionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    ViewSet for PhotoCollection (photo galleries).
    List all galleries with pagination, retrieve specific gallery with all photos.

    **Caching:**
    Uses Redis cache with 1-hour TTL for list view. Galleries are fairly static.
    Detail views are not cached as they include view counting.
    """

    permission_classes = [IsAuthenticated, CanAccessHiddenContent]
    queryset = PhotoCollection.objects.all()
    lookup_field = "hash"

    def get_serializer_class(self):
        if self.action == "list":
            return PhotoCollectionListSerializer
        return PhotoCollectionSerializer

    def get_queryset(self):
        from django.db.models import Count

        queryset = PhotoCollection.objects.all()
        queryset = apply_hidden_filter(queryset, self.request)
        # Prefetch related photos for detail view
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("photos")
        ordering = resolve_ordering(
            self.request,
            allowed={
                "title",
                "-title",
                "created_date",
                "-created_date",
                "views",
                "-views",
                "photo_count",
                "-photo_count",
            },
            default="-created_date",
        )
        if ordering.lstrip("-") == "photo_count":
            queryset = queryset.annotate(photo_count_sort=Count("photos"))
            ordering = ordering.replace("photo_count", "photo_count_sort")
        return queryset.order_by(ordering)

    def retrieve(self, request, *args, **kwargs):
        """Increment views when retrieving a gallery (not cached)"""
        instance = self.get_object()
        instance.views += 1
        instance.save(update_fields=["views"])
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="page",
                type=int,
                description="Page number for pagination",
                required=False,
            ),
        ],
        responses={200: PhotoCollectionListSerializer(many=True)},
    )
    def list(self, request, *args, **kwargs):
        """List all photo galleries with pagination and Redis cache"""
        # Build cache key from params
        cache_params = {
            "hidden": "true" if resolve_hidden_mode(request) else "false",
            "page": request.query_params.get("page", "1"),
            "page_size": request.query_params.get("page_size", ""),
            "ordering": request.query_params.get("ordering", ""),
        }

        # Try cache (7 days - permanent until media_pipeline clears)
        cached = redis_cache.get_global("photo_galleries:list", cache_params)
        if cached is not None:
            return Response(cached)

        # Cache miss - fetch from DB
        response = super().list(request, *args, **kwargs)

        # Cache the response data (7 days TTL)
        redis_cache.set_global(
            "photo_galleries:list", response.data, cache_params, ttl=60 * 60 * 24 * 7
        )

        return response


# User Playlists Management
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def user_playlists_view(request):
    """
    GET: list the user's private playlists (respecting visibility mode).
    POST: create a playlist ({"name": "..."}). A superuser browsing in
    hidden mode creates a hidden playlist so the two libraries never mix.
    """
    if request.method == "POST":
        name = str(request.data.get("name", "")).strip()
        if not name:
            return Response({"error": "name is required"}, status=400)
        if len(name) > 255:
            return Response({"error": "name is too long"}, status=400)

        playlist = Playlist.objects.create(
            name=name,
            user=request.user,
            hidden=resolve_hidden_mode(request),
        )
        invalidate_user_personalized_cache(request.user.id)
        serializer = PlaylistSerializer(playlist, context={"request": request})
        return Response(serializer.data, status=201)

    # GET: user's playlists, respecting the current visibility mode
    playlists = filter_visible(
        Playlist.objects.filter(user=request.user), request
    ).order_by("-created_date")
    serializer = PlaylistSerializer(
        playlists.prefetch_related("movies", "series"),
        many=True,
        context={"request": request},
    )
    return Response(serializer.data)


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def user_playlist_detail_view(request, hash):
    """Get, rename (PATCH {"name": ...}) or delete a user's playlist."""
    try:
        playlist = get_visible_or_404(
            Playlist.objects.filter(user=request.user), request, hash=hash
        )
    except Http404:
        return Response({"error": "Playlist not found"}, status=404)

    if request.method == "GET":
        serializer = PlaylistSerializer(playlist, context={"request": request})
        return Response(serializer.data)

    elif request.method == "PATCH":
        name = str(request.data.get("name", "")).strip()
        if not name:
            return Response({"error": "name is required"}, status=400)
        if len(name) > 255:
            return Response({"error": "name is too long"}, status=400)
        playlist.name = name
        playlist.save(update_fields=["name", "modified_date"])
        invalidate_user_personalized_cache(request.user.id)
        serializer = PlaylistSerializer(playlist, context={"request": request})
        return Response(serializer.data)

    elif request.method == "DELETE":
        playlist.delete()
        invalidate_user_personalized_cache(request.user.id)
        return Response(status=204)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def playlist_add_movie_view(request, hash):
    """Add a movie to a user's playlist"""
    try:
        playlist = Playlist.objects.get(hash=hash, user=request.user)
    except Playlist.DoesNotExist:
        return Response({"error": "Playlist not found"}, status=404)

    movie_hash = request.data.get("movie_hash")
    if not movie_hash:
        return Response({"error": "movie_hash is required"}, status=400)

    try:
        movie = Movie.objects.get(hash=movie_hash)
        # Regular users may only reference fully-public movies (404 so the
        # existence of hidden movies never leaks through playlists).
        assert_can_reference(movie, request.user)
        playlist.movies.add(movie)
        invalidate_user_personalized_cache(request.user.id)
        return Response({"message": "Movie added to playlist"})
    except (Movie.DoesNotExist, Http404):
        return Response({"error": "Movie not found"}, status=404)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def playlist_remove_movie_view(request, hash):
    """Remove a movie from a user's playlist"""
    try:
        playlist = Playlist.objects.get(hash=hash, user=request.user)
    except Playlist.DoesNotExist:
        return Response({"error": "Playlist not found"}, status=404)

    movie_hash = request.data.get("movie_hash")
    if not movie_hash:
        return Response({"error": "movie_hash is required"}, status=400)

    try:
        movie = Movie.objects.get(hash=movie_hash)
        # Same write-reference rule as adding (no hidden existence leak).
        assert_can_reference(movie, request.user)
        playlist.movies.remove(movie)
        invalidate_user_personalized_cache(request.user.id)
        return Response({"message": "Movie removed from playlist"})
    except (Movie.DoesNotExist, Http404):
        return Response({"error": "Movie not found"}, status=404)


def _playlist_for_user(request, hash):
    try:
        return Playlist.objects.get(hash=hash, user=request.user)
    except Playlist.DoesNotExist:
        raise Http404


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def playlist_add_media_view(request, hash):
    """Add a TV series to a user's playlist."""
    try:
        playlist = _playlist_for_user(request, hash)
    except Http404:
        return Response({"error": "Playlist not found"}, status=404)

    media_hash = request.data.get("media_hash")
    if not media_hash:
        return Response({"error": "media_hash is required"}, status=400)
    try:
        media = Media.objects.select_related("content").get(hash=media_hash)
        assert_can_reference(media, request.user)
    except (Media.DoesNotExist, Http404):
        return Response({"error": "Media not found"}, status=404)

    playlist.series.add(media)
    invalidate_user_personalized_cache(request.user.id)
    return Response({"message": "Series added to playlist"})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def playlist_remove_media_view(request, hash):
    """Remove a TV series from a user's playlist."""
    try:
        playlist = _playlist_for_user(request, hash)
    except Http404:
        return Response({"error": "Playlist not found"}, status=404)

    media_hash = request.data.get("media_hash")
    if not media_hash:
        return Response({"error": "media_hash is required"}, status=400)
    try:
        media = Media.objects.select_related("content").get(hash=media_hash)
        assert_can_reference(media, request.user)
    except (Media.DoesNotExist, Http404):
        return Response({"error": "Media not found"}, status=404)

    playlist.series.remove(media)
    invalidate_user_personalized_cache(request.user.id)
    return Response({"message": "Series removed from playlist"})


@extend_schema(tags=["Search"])
@api_view(["GET"])
@permission_classes([IsAuthenticated, CanAccessHiddenContent])
def unified_search_view(request):
    """
    Unified search across Movies, Episodes, Media (shows), and Contents.

    Hidden-mode rules are respected via `apply_hidden_filter` and user role:
    - superuser + hidden=true -> only hidden items
    - otherwise -> only public items
    """
    from django.core.paginator import Paginator

    CDN_BASE = settings.MEDIA_CDN_BASE
    MAX_PER_BUCKET = 300

    search_query = request.query_params.get("search", "").strip()
    genre_filter = request.query_params.get("genre", "")
    tag_filter = request.query_params.get("tag", "")
    ordering = request.query_params.get(
        "ordering", "relevance" if search_query else "-created_date"
    )

    try:
        page_number = max(int(request.query_params.get("page", 1)), 1)
    except (TypeError, ValueError):
        page_number = 1

    try:
        page_size = int(request.query_params.get("page_size", 20))
    except (TypeError, ValueError):
        page_size = 20
    page_size = max(1, min(page_size, 100))

    # Parse genre and tag filters
    genre_hashes = [g.strip() for g in genre_filter.split(",") if g.strip()]
    tag_hashes = [t.strip() for t in tag_filter.split(",") if t.strip()]

    hidden_mode = (
        request.user.is_authenticated
        and request.user.is_superuser
        and resolve_hidden_mode(request)
    )

    # Build watchlist maps once
    watchlist_movie_hashes = set()
    watchlist_episode_hashes = set()
    if request.user.is_authenticated:
        watchlist_movie_hashes = set(
            WatchList.objects.filter(user=request.user, movie__isnull=False).values_list(
                "movie__hash", flat=True
            )
        )
        watchlist_episode_hashes = set(
            WatchList.objects.filter(
                user=request.user, episode__isnull=False
            ).values_list("episode__hash", flat=True)
        )

    def file_url(file_field):
        if file_field:
            return f"{CDN_BASE}{file_field.url}"
        return None

    def score_text(value, query):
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

    results = []

    # Movies
    movie_queryset = apply_hidden_filter(
        Movie.objects.prefetch_related("genre", "tag"), request
    )
    if search_query:
        movie_queryset = movie_queryset.filter(
            Q(title__icontains=search_query) | Q(description__icontains=search_query)
        )
    if genre_hashes:
        movie_queryset = movie_queryset.filter(genre__hash__in=genre_hashes)
    if tag_hashes:
        movie_queryset = movie_queryset.filter(tag__hash__in=tag_hashes)
    movie_queryset = movie_queryset.distinct()[:MAX_PER_BUCKET]

    for movie in movie_queryset:
        relevance = 0
        relevance += score_text(movie.title, search_query)
        relevance += score_text(movie.description, search_query) // 2

        results.append(
            {
                "hash": movie.hash,
                "title": movie.title,
                "description": movie.description,
                "cover": file_url(movie.cover),
                "backdrop": file_url(movie.backdrop),
                "date": movie.date.isoformat() if movie.date else None,
                "year": movie.date.year if movie.date else None,
                "type": "movie",
                "duration": movie.duration,
                "views": movie.views,
                "created_date": (
                    movie.created_date.isoformat() if movie.created_date else None
                ),
                "is_watchlist": movie.hash in watchlist_movie_hashes,
                "url": f"/player/{movie.hash}",
                "_relevance": relevance,
            }
        )

    # Episodes
    episode_queryset = apply_hidden_filter(
        Episode.objects.select_related("season__media__content").prefetch_related(
            "tag", "season__media__genre", "season__media__tag"
        ),
        request,
    )
    if not hidden_mode:
        episode_queryset = episode_queryset.filter(
            season__hidden=False,
            season__media__hidden=False,
            season__media__content__hidden=False,
        )
    if search_query:
        episode_queryset = episode_queryset.filter(
            Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(season__media__name__icontains=search_query)
            | Q(season__media__content__name__icontains=search_query)
        )
    if genre_hashes:
        episode_queryset = episode_queryset.filter(
            season__media__genre__hash__in=genre_hashes
        )
    if tag_hashes:
        episode_queryset = episode_queryset.filter(
            Q(tag__hash__in=tag_hashes) | Q(season__media__tag__hash__in=tag_hashes)
        )
    episode_queryset = episode_queryset.distinct()[:MAX_PER_BUCKET]

    for episode in episode_queryset:
        media = episode.season.media if episode.season else None
        content = media.content if media else None

        relevance = 0
        relevance += score_text(episode.title, search_query)
        relevance += score_text(episode.description, search_query) // 2
        if media:
            relevance += score_text(media.name, search_query) // 2
        if content:
            relevance += score_text(content.name, search_query) // 3

        results.append(
            {
                "hash": episode.hash,
                "title": episode.title,
                "description": episode.description,
                "cover": file_url(episode.cover) or file_url(media.cover if media else None),
                "backdrop": file_url(media.backdrop if media else None),
                "date": episode.date.isoformat() if episode.date else None,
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
                "created_date": (
                    episode.created_date.isoformat() if episode.created_date else None
                ),
                "is_watchlist": episode.hash in watchlist_episode_hashes,
                "url": f"/player/{episode.hash}",
                "_relevance": relevance,
            }
        )

    # Media (shows)
    media_queryset = apply_hidden_filter(
        Media.objects.select_related("content").prefetch_related("genre", "tag"),
        request,
    )
    if not hidden_mode:
        media_queryset = media_queryset.filter(content__hidden=False)
    if search_query:
        media_queryset = media_queryset.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(content__name__icontains=search_query)
        )
    if genre_hashes:
        media_queryset = media_queryset.filter(genre__hash__in=genre_hashes)
    if tag_hashes:
        media_queryset = media_queryset.filter(tag__hash__in=tag_hashes)
    media_queryset = media_queryset.distinct()[:MAX_PER_BUCKET]

    for media in media_queryset:
        if hidden_mode:
            seasons_count = media.season_set.filter(hidden=True).count()
        else:
            seasons_count = media.season_set.filter(hidden=False).count()

        relevance = 0
        relevance += score_text(media.name, search_query)
        relevance += score_text(media.description, search_query) // 2
        relevance += score_text(media.content.name if media.content else "", search_query) // 3

        results.append(
            {
                "hash": media.hash,
                "title": media.name,
                "description": media.description,
                "cover": file_url(media.cover),
                "backdrop": file_url(media.backdrop),
                "date": media.date.isoformat() if media.date else None,
                "year": media.date.year if media.date else None,
                "type": "media",
                "seasons": seasons_count,
                "views": 0,
                "content_hash": media.content.hash if media.content else None,
                "content_name": media.content.name if media.content else None,
                "created_date": (
                    media.created_date.isoformat() if media.created_date else None
                ),
                "is_watchlist": False,
                "url": f"/media/{media.hash}",
                "_relevance": relevance,
            }
        )

    # Content categories
    content_queryset = apply_hidden_filter(Content.objects.all(), request)
    if search_query:
        content_queryset = content_queryset.filter(name__icontains=search_query)
    if genre_hashes:
        content_queryset = content_queryset.filter(media__genre__hash__in=genre_hashes)
    if tag_hashes:
        content_queryset = content_queryset.filter(media__tag__hash__in=tag_hashes)
    content_queryset = content_queryset.distinct()[:MAX_PER_BUCKET]
    for content in content_queryset:
        relevance = score_text(content.name, search_query)
        results.append(
            {
                "hash": content.hash,
                "title": content.name,
                "description": None,
                "cover": file_url(content.cover),
                "backdrop": None,
                "date": None,
                "year": None,
                "type": "content",
                "duration": None,
                "views": 0,
                "created_date": (
                    content.created_date.isoformat() if content.created_date else None
                ),
                "is_watchlist": False,
                "url": f"/content/{content.hash}",
                "_relevance": relevance,
            }
        )

    # Sort mixed results
    if ordering == "relevance":
        results.sort(
            key=lambda x: (x.get("_relevance", 0), x.get("created_date") or ""),
            reverse=True,
        )
    else:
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
            # Fallback to created_date
            results.sort(key=lambda x: x.get("created_date") or "", reverse=reverse)

    # Paginate
    paginator = Paginator(results, page_size)
    page_obj = paginator.get_page(page_number)

    def page_url(page):
        params = request.query_params.copy()
        params["page"] = page
        params["page_size"] = page_size
        return f"/search/?{params.urlencode()}"

    payload = list(page_obj)
    for item in payload:
        item.pop("_relevance", None)

    return Response(
        {
            "results": payload,
            "count": paginator.count,
            "page": page_number,
            "page_size": page_size,
            "total_pages": paginator.num_pages,
            "has_next": page_obj.has_next(),
            "has_previous": page_obj.has_previous(),
            "next": page_url(page_obj.next_page_number()) if page_obj.has_next() else None,
            "previous": page_url(page_obj.previous_page_number())
            if page_obj.has_previous()
            else None,
        }
    )
