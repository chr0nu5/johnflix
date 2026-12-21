from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import lume, screening, studio, cinema
from .config_views import site_config_view
from .discovery_views import (
    browse_rail_view,
    discovery_collections_view,
    discovery_coverage_view,
    discovery_explore_view,
    discovery_hidden_gems_view,
    discovery_surprise_view,
)
from .search import search_suggest_view, search_view_v2
from .signal_views import signals_batch_view, signals_impressions_view
from .views import (
    ContentViewSet,
    EpisodeViewSet,
    GenreViewSet,
    MediaViewSet,
    MovieViewSet,
    PhotoCollectionViewSet,
    TagViewSet,
    adjust_subtitle_offset_view,
    content_continue_watching_view,
    content_detail_view,
    content_list_paginated_view,
    content_media_continue_watching_view,
    content_media_list_paginated_view,
    content_media_list_view,
    content_media_recommended_view,
    content_recently_added_view,
    content_recommended_view,
    contents_menu_view,
    episode_realtime_subtitle_status,
    episode_detail_view,
    home_feed_view,
    media_detail_view,
    media_season_episodes_view,
    media_seasons_view,
    movie_detail_view,
    movies_continue_watching_view,
    movies_recently_added_view,
    movies_recommended_view,
    playlist_add_movie_view,
    playlist_add_media_view,
    playlist_remove_movie_view,
    playlist_remove_media_view,
    playlists_list_view,
    profile_view,
    profile_activity_view,
    movie_realtime_subtitle_status,
    save_progress_view,
    unified_search_view,
    user_playlist_detail_view,
    user_playlists_view,
    watchlist_view,
)

router = DefaultRouter()
router.register(r"contents", ContentViewSet, basename="content")
router.register(r"genres", GenreViewSet, basename="genre")
router.register(r"tags", TagViewSet, basename="tag")
router.register(r"movies", MovieViewSet, basename="movie")
router.register(r"episodes", EpisodeViewSet, basename="episode")
router.register(r"photo-galleries", PhotoCollectionViewSet, basename="photo-gallery")

urlpatterns = [
    path("cinema/programme/", cinema.programme),
    path("cinema/diary/", cinema.diary),
    path("cinema/room/", cinema.room),
    path("cinema/channel/", cinema.channel),
    path("cinema/scenes/", cinema.scenes),
    path("cinema/quality/", cinema.quality),
    path("studio/operations/", studio.operations),
    path("studio/catalog/<str:kind>/", studio.inventory),
    path("studio/catalog/<str:kind>/batch/", studio.batch),
    path("studio/catalog/<str:kind>/<str:key>/", studio.detail),
    path("studio/catalog/<str:kind>/<str:key>/verify/", studio.verify),
    path("discovery/libraries/", screening.libraries),
    path("discovery/network/", screening.network),
    path("screening/<str:hash>/", screening.screening),
    path("favorites/", screening.favorites),
    path("discovery/save-selection/", lume.save_selection),
    path("discovery/session/", lume.session),
    path("studio/", lume.studio),
    path("studio/movies/<str:hash>/", lume.edit_movie),
    path("studio/movies/<str:hash>/preview/", lume.tmdb_preview),
    path("config/", site_config_view, name="site_config"),
    path("profile/", profile_view, name="profile"),
    path("profile/activity/", profile_activity_view, name="profile_activity"),
    path("home/feed/", home_feed_view, name="home_feed"),
    path("contents/menu/", contents_menu_view, name="contents_menu"),
    path(
        "contents/all/",
        content_list_paginated_view,
        name="content_list_paginated",
    ),
    path(
        "contents/recently-added/",
        content_recently_added_view,
        name="content_recently_added",
    ),
    path(
        "contents/continue-watching/",
        content_continue_watching_view,
        name="content_continue_watching",
    ),
    path(
        "contents/recommended/",
        content_recommended_view,
        name="content_recommended",
    ),
    path("contents/<str:hash>/", content_detail_view, name="content_detail"),
    path(
        "contents/<str:hash>/media/all/",
        content_media_list_paginated_view,
        name="content_media_list_paginated",
    ),
    path(
        "contents/<str:hash>/media/",
        content_media_list_view,
        name="content_media_list",
    ),
    path(
        "contents/<str:hash>/media/continue-watching/",
        content_media_continue_watching_view,
        name="content_media_continue_watching",
    ),
    path(
        "contents/<str:hash>/media/recommended/",
        content_media_recommended_view,
        name="content_media_recommended",
    ),
    path(
        "movies/recently-added/",
        movies_recently_added_view,
        name="movies_recently_added",
    ),
    path(
        "movies/recommended/",
        movies_recommended_view,
        name="movies_recommended",
    ),
    path(
        "movies/continue-watching/",
        movies_continue_watching_view,
        name="movies_continue_watching",
    ),
    path("playlists/", playlists_list_view, name="playlists_list"),
    path("user/playlists/", user_playlists_view, name="user_playlists"),
    path(
        "user/playlists/<str:hash>/",
        user_playlist_detail_view,
        name="user_playlist_detail",
    ),
    path(
        "user/playlists/<str:hash>/add-movie/",
        playlist_add_movie_view,
        name="playlist_add_movie",
    ),
    path(
        "user/playlists/<str:hash>/remove-movie/",
        playlist_remove_movie_view,
        name="playlist_remove_movie",
    ),
    path(
        "user/playlists/<str:hash>/add-media/",
        playlist_add_media_view,
        name="playlist_add_media",
    ),
    path(
        "user/playlists/<str:hash>/remove-media/",
        playlist_remove_media_view,
        name="playlist_remove_media",
    ),
    path("watchlist/", watchlist_view, name="watchlist"),
    path("movies/progress/", save_progress_view, name="save_progress"),
    path("movies/<str:hash>/", movie_detail_view, name="movie_detail"),
    path("episodes/<str:hash>/", episode_detail_view, name="episode_detail"),
    path(
        "media/<str:hash>/toggle-watchlist/",
        MediaViewSet.as_view({"post": "toggle_watchlist"}),
        name="media_toggle_watchlist",
    ),
    path("media/<str:hash>/", media_detail_view, name="media_detail"),
    path("media/<str:hash>/seasons/", media_seasons_view, name="media_seasons"),
    path(
        "media/<str:hash>/seasons/<int:season_number>/episodes/",
        media_season_episodes_view,
        name="media_season_episodes",
    ),
    path(
        "subtitles/adjust-offset/",
        adjust_subtitle_offset_view,
        name="adjust_subtitle_offset",
    ),
    path(
        "movies/<str:hash>/subtitle-realtime/",
        movie_realtime_subtitle_status,
        name="realtime_subtitle_status",
    ),
    path(
        "episodes/<str:hash>/subtitle-realtime/",
        episode_realtime_subtitle_status,
        name="episode_realtime_subtitle_status",
    ),
    # Search v2 (suggest must precede the catch-all search route).
    # `unified_search_view` is kept importable as the legacy reference
    # implementation but is no longer routed.
    path("search/suggest/", search_suggest_view, name="search_suggest"),
    path("search/", search_view_v2, name="unified_search"),
    path(
        "discovery/coverage/",
        discovery_coverage_view,
        name="discovery_coverage",
    ),
    path("discovery/explore/", discovery_explore_view, name="discovery_explore"),
    path(
        "discovery/surprise/",
        discovery_surprise_view,
        name="discovery_surprise",
    ),
    path(
        "discovery/hidden-gems/",
        discovery_hidden_gems_view,
        name="discovery_hidden_gems",
    ),
    path(
        "discovery/collections/",
        discovery_collections_view,
        name="discovery_collections",
    ),
    path("browse/<str:rail_id>/", browse_rail_view, name="browse_rail"),
    path("signals/", signals_batch_view, name="signals_batch"),
    path(
        "signals/impressions/",
        signals_impressions_view,
        name="signals_impressions",
    ),
    path("", include(router.urls)),
]
