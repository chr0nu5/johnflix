from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from django.db.models import Count
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from shared.helper import Helper
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import display

from .models import (
    AISubtitleTrack,
    AudioTrack,
    Content,
    Episode,
    Genre,
    Media,
    Movie,
    Photo,
    PhotoCollection,
    Playlist,
    Progress,
    Season,
    SiteConfig,
    Subtitle,
    SubtitleRealtime,
    Tag,
    WatchList,
    WatchParty,
)

helper = Helper()

# Unregister default User and Group admin
admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(AudioTrack)
class AudioTrackAdmin(ModelAdmin):
    list_display = ("label", "language", "created_date")
    list_filter = ("language", "created_date")
    search_fields = ("label", "language")
    readonly_fields = ("created_date", "modified_date")

    fieldsets = (
        ("Audio", {"fields": ("label", "language", "audio", "time_offset")}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )


# User Admin with Unfold
@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "is_staff",
        "date_joined",
    )
    list_filter = ("is_staff", "is_superuser", "is_active", "date_joined")
    search_fields = ("username", "first_name", "last_name", "email")


# Group Admin with Unfold
@admin.register(Group)
class GroupAdmin(ModelAdmin):
    search_fields = ("name",)
    filter_horizontal = ("permissions",)


@admin.register(Photo)
class PhotoAdmin(ModelAdmin):
    list_display = ("photo_preview", "hidden", "collection_count", "created_date")
    list_filter = ("hidden", "created_date")
    list_editable = ("hidden",)
    search_fields = ("photo",)
    readonly_fields = ("photo_large_preview", "created_date", "modified_date")

    fieldsets = (
        ("Photo", {"fields": ("photo", "photo_large_preview")}),
        ("Settings", {"fields": ("hidden",)}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Photo")
    def photo_preview(self, obj):
        if obj.photo:
            return format_html(
                '<img src="{}" style="width: 96px; height: 64px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.photo.url),
            )
        return "-"

    @display(description="Photo Preview")
    def photo_large_preview(self, obj):
        if obj.photo:
            return format_html(
                '<img src="{}" style="max-width: 640px; max-height: 480px; object-fit: contain; border-radius: 8px;" />',
                helper.create_presigned_url(obj.photo.url),
            )
        return "No photo"

    @display(description="Galleries")
    def collection_count(self, obj):
        return obj.photocollection_set.count()


@admin.register(PhotoCollection)
class PhotoCollectionAdmin(ModelAdmin):
    list_display = (
        "cover_preview",
        "title",
        "photo_count",
        "views",
        "hidden",
        "created_date",
    )
    list_filter = ("hidden", "created_date")
    list_editable = ("hidden",)
    search_fields = ("title", "description", "hash")
    readonly_fields = (
        "hash",
        "cover_large_preview",
        "created_date",
        "modified_date",
    )
    autocomplete_fields = ("genre", "tag", "photos")

    fieldsets = (
        ("Basic Information", {"fields": ("title", "hash", "description")}),
        ("Media", {"fields": ("cover", "cover_large_preview", "photos")}),
        ("Classification", {"fields": ("genre", "tag")}),
        ("Statistics", {"fields": ("views",)}),
        ("Settings", {"fields": ("hidden",)}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover")
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 96px; height: 64px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 640px; max-height: 480px; object-fit: contain; border-radius: 8px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Photos")
    def photo_count(self, obj):
        return obj.photos.count()


# Inline Classes
class MediaInline(TabularInline):
    model = Media
    extra = 0
    fields = ("name", "date", "hidden", "season_count")
    readonly_fields = ("season_count",)
    show_change_link = True

    @display(description="Seasons")
    def season_count(self, obj):
        if obj.pk:
            return obj.season_set.count()
        return 0


class SeasonInline(TabularInline):
    model = Season
    extra = 0
    fields = ("number", "title", "hidden", "episode_count")
    readonly_fields = ("episode_count",)
    show_change_link = True

    @display(description="Episodes")
    def episode_count(self, obj):
        if obj.pk:
            return obj.episode_set.count()
        return 0


class EpisodeInline(TabularInline):
    model = Episode
    extra = 0
    fields = ("number", "title", "duration", "hidden", "views")
    readonly_fields = ("views",)
    show_change_link = True


# Genre Admin
@admin.register(Genre)
class GenreAdmin(ModelAdmin):
    list_display = (
        "name",
        "cover_preview",
        "hidden",
        "featured",
        "content_count",
        "created_date",
    )
    list_filter = ("hidden", "featured", "created_date")
    search_fields = ("name", "description")
    list_editable = ("hidden", "featured")
    readonly_fields = ("hash", "created_date", "modified_date", "cover_large_preview")

    fieldsets = (
        ("Basic Information", {"fields": ("name", "hash", "description")}),
        ("Media", {"fields": ("cover", "cover_large_preview")}),
        ("Settings", {"fields": ("hidden", "featured")}),
        (
            "Metadata",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover", label=True)
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 50px; height: 50px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 300px; border-radius: 8px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Content", ordering="content_count")
    def content_count(self, obj):
        count = obj.movie_set.count()
        return f"{count} movies"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(content_count=Count("movie"))


# Tag Admin
@admin.register(Tag)
class TagAdmin(ModelAdmin):
    list_display = (
        "name",
        "cover_preview",
        "hidden",
        "appearances",
        "created_date",
    )
    list_filter = ("hidden", "created_date")
    search_fields = ("name",)
    list_editable = ("hidden",)
    readonly_fields = ("hash", "created_date", "modified_date", "cover_large_preview")

    fieldsets = (
        ("Basic Information", {"fields": ("name", "hash", "order", "tmdb_id")}),
        ("Media", {"fields": ("cover", "cover_large_preview")}),
        ("Settings", {"fields": ("hidden",)}),
        (
            "Metadata",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover", label=True)
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 50px; height: 50px; object-fit: cover; border-radius: 50%;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 200px; border-radius: 50%;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Appearances", ordering="appearances")
    def appearances(self, obj):
        movies = obj.movie_set.count()
        episodes = obj.episode_set.count()
        total = movies + episodes
        return f"{total} ({movies}M + {episodes}E)"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(appearances=Count("movie") + Count("episode"))


# Movie Admin
@admin.register(Movie)
class MovieAdmin(ModelAdmin):
    list_display = (
        "cover_preview",
        "title",
        "date",
        "duration_display",
        "views",
        "rating_display",
        "hidden",
        "created_date",
    )
    list_filter = (
        "hidden",
        "created_date",
        "date",
        ("genre", admin.RelatedOnlyFieldListFilter),
    )
    search_fields = ("title", "description", "tagline", "hash")
    list_editable = ("hidden",)
    readonly_fields = (
        "hash",
        "created_date",
        "modified_date",
        "cover_large_preview",
        "backdrop_large_preview",
        "video_info",
    )
    autocomplete_fields = ("genre", "tag", "audio_tracks")

    fieldsets = (
        ("Basic Information", {"fields": ("title", "hash", "description", "tagline")}),
        (
            "Media Files",
            {
                "fields": (
                    "cover",
                    "cover_large_preview",
                    "backdrop",
                    "backdrop_large_preview",
                    "media",
                    "video_info",
                )
            },
        ),
        ("Classification", {"fields": ("genre", "tag")}),
        (
            "Technical Details",
            {
                "fields": (
                    "duration",
                    "frames",
                    "width",
                    "height",
                    "subtitle",
                    "audio_tracks",
                )
            },
        ),
        (
            "Metadata",
            {
                "fields": (
                    "date",
                    "views",
                    "bypass_metadata",
                    "metadata",
                    "keywords",
                )
            },
        ),
        (
            "TMDB Information",
            {
                "fields": (
                    "tmdb_rating",
                    "tmdb_votes",
                    "tmdb_popularity",
                    "original_language",
                    "budget",
                    "revenue",
                ),
                "classes": ("collapse",),
            },
        ),
        ("Settings", {"fields": ("hidden",)}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover", label=True)
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 60px; height: 90px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 300px; border-radius: 8px; box-shadow: 0 4px 8px rgba(0,0,0,0.2);" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Backdrop Preview")
    def backdrop_large_preview(self, obj):
        if obj.backdrop:
            return format_html(
                '<img src="{}" style="max-width: 600px; border-radius: 8px; box-shadow: 0 4px 8px rgba(0,0,0,0.2);" />',
                helper.create_presigned_url(obj.backdrop.url),
            )
        return "No backdrop image"

    @display(description="Duration")
    def duration_display(self, obj):
        if obj.duration:
            hours = obj.duration // 3600
            minutes = (obj.duration % 3600) // 60
            if hours > 0:
                return f"{hours}h {minutes}m"
            return f"{minutes} min"
        return "-"

    @display(description="Rating", ordering="tmdb_rating")
    def rating_display(self, obj):
        if obj.tmdb_rating:
            stars = "⭐" * int(obj.tmdb_rating / 2)
            return f"{stars} {obj.tmdb_rating}/10"
        return "-"

    @display(description="Video Information")
    def video_info(self, obj):
        info = []
        if obj.width and obj.height:
            info.append(f"Resolution: {obj.width}x{obj.height}")
        if obj.frames:
            info.append(f"Frames: {obj.frames:,}")
        if obj.duration:
            info.append(f"Duration: {obj.duration}s")
        return mark_safe("<br>".join(info)) if info else "No video information"


# Content Admin (TV Shows)
@admin.register(Content)
class ContentAdmin(ModelAdmin):
    list_display = (
        "cover_preview",
        "name",
        "media_count",
        "seasons_count",
        "total_episodes",
        "hidden",
        "created_date",
    )
    list_filter = ("hidden", "created_date")
    search_fields = ("name", "hash")
    list_editable = ("hidden",)
    readonly_fields = ("hash", "created_date", "modified_date", "cover_large_preview")
    inlines = [MediaInline]

    fieldsets = (
        ("Basic Information", {"fields": ("name", "hash")}),
        ("Media", {"fields": ("cover", "cover_large_preview")}),
        ("Settings", {"fields": ("hidden",)}),
        (
            "Metadata",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover", label=True)
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 60px; height: 90px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 300px; border-radius: 8px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Media", ordering="media_count")
    def media_count(self, obj):
        return obj.media_count

    @display(description="Seasons", ordering="seasons_count")
    def seasons_count(self, obj):
        return obj.seasons_count

    @display(description="Episodes", ordering="total_episodes")
    def total_episodes(self, obj):
        return obj.total_episodes

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(
            media_count=Count("media"),
            seasons_count=Count("media__season"),
            total_episodes=Count("media__season__episode"),
        )


# Media Admin (Anime)
@admin.register(Media)
class MediaAdmin(ModelAdmin):
    list_display = (
        "cover_preview",
        "name",
        "content",
        "seasons_count",
        "total_episodes",
        "metadata_status",
        "rating_display",
        "hidden",
        "created_date",
    )
    list_filter = (
        "hidden",
        "metadata",
        "bypass_metadata",
        "status",
        "created_date",
        ("content", admin.RelatedOnlyFieldListFilter),
    )
    search_fields = ("name", "description", "hash", "content__name")
    list_editable = ("hidden",)
    readonly_fields = (
        "hash",
        "created_date",
        "modified_date",
        "cover_large_preview",
        "backdrop_preview",
    )
    autocomplete_fields = ("content", "genre", "tag")
    inlines = [SeasonInline]

    fieldsets = (
        (
            "Basic Information",
            {"fields": ("name", "hash", "content", "description", "tagline")},
        ),
        (
            "Media",
            {
                "fields": (
                    "cover",
                    "cover_large_preview",
                    "backdrop",
                    "backdrop_preview",
                )
            },
        ),
        ("Classification", {"fields": ("genre", "tag")}),
        ("Metadata", {"fields": ("date", "metadata", "bypass_metadata")}),
        (
            "TMDB Information",
            {
                "fields": (
                    "tmdb_id",
                    "tmdb_rating",
                    "tmdb_votes",
                    "tmdb_popularity",
                    "original_language",
                    "first_air_date",
                    "last_air_date",
                    "number_of_seasons",
                    "number_of_episodes",
                    "status",
                ),
                "classes": ("collapse",),
            },
        ),
        ("Settings", {"fields": ("hidden",)}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover", label=True)
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 60px; height: 90px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 300px; border-radius: 8px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Backdrop Preview")
    def backdrop_preview(self, obj):
        if obj.backdrop:
            return format_html(
                '<img src="{}" style="max-width: 600px; border-radius: 8px;" />',
                helper.create_presigned_url(obj.backdrop.url),
            )
        return "No backdrop image"

    @display(description="Metadata", label={"✓": "success", "⏭": "info", "✗": "danger"})
    def metadata_status(self, obj):
        if obj.metadata:
            return "✓"
        elif obj.bypass_metadata:
            return "⏭"
        return "✗"

    @display(description="Rating", ordering="tmdb_rating")
    def rating_display(self, obj):
        if obj.tmdb_rating:
            stars = "⭐" * int(obj.tmdb_rating / 2)
            return f"{stars} {obj.tmdb_rating}/10"
        return "-"

    @display(description="Seasons", ordering="seasons_count")
    def seasons_count(self, obj):
        return obj.seasons_count

    @display(description="Episodes", ordering="total_episodes")
    def total_episodes(self, obj):
        return obj.total_episodes

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(
            seasons_count=Count("season", distinct=True),
            total_episodes=Count("season__episode", distinct=True),
        )


# Season Admin
@admin.register(Season)
class SeasonAdmin(ModelAdmin):
    list_display = (
        "cover_preview",
        "number",
        "get_show_name",
        "title",
        "episodes_count",
        "hidden",
        "created_date",
    )
    list_filter = (
        "hidden",
        "created_date",
        ("media", admin.RelatedOnlyFieldListFilter),
    )
    search_fields = ("title", "media__name", "media__content__name", "hash")
    list_editable = ("hidden",)
    readonly_fields = ("hash", "created_date", "modified_date", "cover_large_preview")
    autocomplete_fields = ("media",)
    inlines = [EpisodeInline]

    fieldsets = (
        ("Basic Information", {"fields": ("number", "title", "hash", "description")}),
        ("Parent", {"fields": ("media",)}),
        ("Media", {"fields": ("cover", "cover_large_preview")}),
        ("Metadata", {"fields": ("date", "tmdb_id", "episode_count")}),
        ("Settings", {"fields": ("hidden",)}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover", label=True)
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 60px; height: 90px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 300px; border-radius: 8px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Show", ordering="media__name")
    def get_show_name(self, obj):
        if obj.media:
            if obj.media.content:
                return f"{obj.media.content.name} - {obj.media.name}"
            return obj.media.name
        return "-"

    @display(description="Episodes", ordering="episodes_count")
    def episodes_count(self, obj):
        return obj.episodes_count

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related("media", "media__content").annotate(
            episodes_count=Count("episode")
        )


# Episode Admin
@admin.register(Episode)
class EpisodeAdmin(ModelAdmin):
    list_display = (
        "cover_preview",
        "get_show_name",
        "season",
        "number",
        "title",
        "duration_display",
        "views",
        "hidden",
    )
    list_filter = (
        "hidden",
        "created_date",
        "date",
        ("season__media", admin.RelatedOnlyFieldListFilter),
    )
    search_fields = (
        "title",
        "description",
        "season__media__name",
        "season__media__content__name",
        "hash",
    )
    list_editable = ("hidden",)
    readonly_fields = (
        "hash",
        "created_date",
        "modified_date",
        "cover_large_preview",
        "video_info",
    )
    autocomplete_fields = ("season", "tag", "audio_tracks")

    fieldsets = (
        (
            "Basic Information",
            {"fields": ("season", "number", "title", "hash", "description")},
        ),
        (
            "Media Files",
            {"fields": ("cover", "cover_large_preview", "media", "video_info")},
        ),
        ("Classification", {"fields": ("tag",)}),
        (
            "Technical Details",
            {
                "fields": (
                    "duration",
                    "frames",
                    "width",
                    "height",
                    "subtitle",
                    "audio_tracks",
                )
            },
        ),
        ("Metadata", {"fields": ("date", "views")}),
        ("Settings", {"fields": ("hidden",)}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover", label=True)
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="width: 90px; height: 50px; object-fit: cover; border-radius: 4px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "-"

    @display(description="Cover Preview")
    def cover_large_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 400px; border-radius: 8px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Show")
    def get_show_name(self, obj):
        if obj.season and obj.season.media:
            if obj.season.media.content:
                return f"{obj.season.media.content.name} - {obj.season.media.name}"
            return obj.season.media.name
        return "-"

    @display(description="Duration")
    def duration_display(self, obj):
        if obj.duration:
            minutes = int(obj.duration // 60)
            seconds = int(obj.duration % 60)
            return f"{minutes}:{seconds:02d}"
        return "-"

    @display(description="Video Information")
    def video_info(self, obj):
        info = []
        if obj.width and obj.height:
            info.append(f"Resolution: {obj.width}x{obj.height}")
        if obj.frames:
            info.append(f"Frames: {obj.frames:,}")
        if obj.duration:
            info.append(f"Duration: {obj.duration}s")
        return mark_safe("<br>".join(info)) if info else "No video information"


# Subtitle Admin
@admin.register(Subtitle)
class SubtitleAdmin(ModelAdmin):
    list_display = (
        "language",
        "label",
        "time_offset",
        "created_date",
    )
    list_filter = ("language", "created_date")
    search_fields = ("label", "language")
    readonly_fields = ("created_date", "modified_date")

    fieldsets = (
        ("Basic Information", {"fields": ("language", "label")}),
        ("File", {"fields": ("vtt", "time_offset")}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )


# Playlist Admin
@admin.register(Playlist)
class PlaylistAdmin(ModelAdmin):
    list_display = (
        "name",
        "movies_count",
        "series_count",
        "hidden",
        "created_date",
    )
    list_filter = ("hidden", "created_date")
    search_fields = ("name",)
    list_editable = ("hidden",)
    readonly_fields = ("hash", "created_date", "modified_date", "cover_preview")
    autocomplete_fields = ("movies", "series")

    fieldsets = (
        ("Basic Information", {"fields": ("name", "hash")}),
        ("Content", {"fields": ("movies", "series")}),
        ("Media", {"fields": ("cover", "cover_preview")}),
        ("Settings", {"fields": ("hidden",)}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Cover Preview")
    def cover_preview(self, obj):
        if obj.cover:
            return format_html(
                '<img src="{}" style="max-width: 300px; border-radius: 8px;" />',
                helper.create_presigned_url(obj.cover.url),
            )
        return "No cover image"

    @display(description="Movies", ordering="movies_count")
    def movies_count(self, obj):
        return obj.movies_count

    @display(description="Series", ordering="series_count")
    def series_count(self, obj):
        return obj.series_count

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.annotate(
            movies_count=Count("movies", distinct=True),
            series_count=Count("series", distinct=True),
        )


# Progress Admin
@admin.register(Progress)
class ProgressAdmin(ModelAdmin):
    list_display = (
        "user",
        "get_content_title",
        "time_display",
        "progress_percentage",
        "modified_date",
    )
    list_filter = ("modified_date", "created_date")
    search_fields = ("user__username", "movie__title", "episode__title")
    readonly_fields = ("created_date", "modified_date")
    autocomplete_fields = ("user", "movie", "episode")

    fieldsets = (
        ("User", {"fields": ("user",)}),
        ("Content", {"fields": ("movie", "episode")}),
        ("Progress", {"fields": ("time", "volume", "speed")}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Content")
    def get_content_title(self, obj):
        if obj.movie:
            return f"🎬 {obj.movie.title}"
        elif obj.episode:
            return f"📺 {obj.episode.title}"
        return "-"

    @display(description="Time")
    def time_display(self, obj):
        if obj.time:
            hours = int(obj.time // 3600)
            minutes = int((obj.time % 3600) // 60)
            seconds = int(obj.time % 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return "00:00:00"

    @display(description="Progress")
    def progress_percentage(self, obj):
        if obj.movie and obj.movie.duration:
            percentage = (obj.time / obj.movie.duration) * 100
            return f"{percentage:.1f}%"
        elif obj.episode and obj.episode.duration:
            percentage = (obj.time / obj.episode.duration) * 100
            return f"{percentage:.1f}%"
        return "-"


# WatchList Admin
@admin.register(WatchList)
class WatchListAdmin(ModelAdmin):
    list_display = ("user", "get_content_title", "created_date")
    list_filter = ("created_date",)
    search_fields = (
        "user__username",
        "movie__title",
        "episode__title",
        "media__name",
    )
    readonly_fields = ("created_date", "modified_date")
    autocomplete_fields = ("user", "movie", "episode", "media")

    fieldsets = (
        ("User", {"fields": ("user",)}),
        ("Content", {"fields": ("movie", "episode", "media")}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Content")
    def get_content_title(self, obj):
        if obj.movie:
            return f"🎬 {obj.movie.title}"
        elif obj.episode:
            return f"📺 {obj.episode.title}"
        elif obj.media:
            return f"📚 {obj.media.name}"
        return "-"


# WatchParty Admin
@admin.register(WatchParty)
class WatchPartyAdmin(ModelAdmin):
    list_display = (
        "hash",
        "user",
        "movie",
        "playing",
        "current_time_display",
        "created_date",
    )
    list_filter = ("playing", "created_date")
    search_fields = ("user__username", "movie__title", "hash")
    readonly_fields = ("hash", "created_date", "modified_date")
    autocomplete_fields = ("user", "movie")

    fieldsets = (
        ("Basic Information", {"fields": ("hash", "user", "movie")}),
        ("Playback", {"fields": ("playing", "current_time")}),
        (
            "System",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    @display(description="Current Time")
    def current_time_display(self, obj):
        if obj.current_time:
            hours = int(obj.current_time // 3600)
            minutes = int((obj.current_time % 3600) // 60)
            seconds = int(obj.current_time % 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return "00:00:00"


@admin.register(SubtitleRealtime)
class SubtitleRealtimeAdmin(ModelAdmin):
    list_display = (
        "movie",
        "language",
        "status",
        "progress",
        "duration_display",
        "total_cues",
        "created_date",
    )
    list_filter = ("status", "language", "created_date")
    search_fields = ("movie__title",)
    readonly_fields = (
        "created_date",
        "updated_date",
        "total_cues",
        "duration_display",
        "cues_preview",
    )

    fieldsets = (
        (
            "Movie",
            {"fields": ("movie",)},
        ),
        (
            "Status",
            {
                "fields": (
                    "status",
                    "progress",
                    "total_chunks",
                    "processed_chunks",
                    "error_message",
                )
            },
        ),
        (
            "Configuration",
            {"fields": ("language", "duration")},
        ),
        (
            "Subtitle Data",
            {
                "fields": ("total_cues", "cues_preview"),
                "classes": ("collapse",),
            },
        ),
        (
            "System",
            {
                "fields": ("created_date", "updated_date"),
                "classes": ("collapse",),
            },
        ),
    )

    @display(description="Duration")
    def duration_display(self, obj):
        if obj.duration:
            hours = int(obj.duration // 3600)
            minutes = int((obj.duration % 3600) // 60)
            seconds = int(obj.duration % 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return "00:00:00"

    @display(description="Total Cues")
    def total_cues(self, obj):
        return len(obj.cues) if obj.cues else 0

    @display(description="Cues Preview")
    def cues_preview(self, obj):
        if not obj.cues or len(obj.cues) == 0:
            return "No cues"

        preview = obj.cues[:3]
        html = "<ul style='margin: 0; padding-left: 20px;'>"
        for cue in preview:
            start = cue.get("start", 0)
            end = cue.get("end", 0)
            text = cue.get("text", "")
            html += f"<li><strong>[{start:.1f}s - {end:.1f}s]</strong>: {text[:100]}...</li>"
        html += "</ul>"
        if len(obj.cues) > 3:
            html += f"<p style='margin-top: 10px;'><em>... and {len(obj.cues) - 3} more cues</em></p>"
        return mark_safe(html)


@admin.register(AISubtitleTrack)
class AISubtitleTrackAdmin(ModelAdmin):
    list_display = (
        "id",
        "content_type",
        "content_hash",
        "language",
        "source_type",
        "status",
        "progress",
        "processed_chunks",
        "total_chunks",
        "updated_date",
    )
    list_filter = (
        "content_type",
        "language",
        "source_type",
        "status",
        "created_date",
        "updated_date",
    )
    search_fields = ("content_hash", "movie__title", "episode__title")
    readonly_fields = (
        "created_date",
        "updated_date",
        "started_at",
        "finished_at",
        "cues_preview",
    )
    autocomplete_fields = ("movie", "episode")

    fieldsets = (
        (
            "Target",
            {"fields": ("content_type", "content_hash", "movie", "episode", "language")},
        ),
        (
            "Processing",
            {
                "fields": (
                    "status",
                    "source_type",
                    "provider",
                    "model",
                    "version",
                    "progress",
                    "total_chunks",
                    "processed_chunks",
                    "duration",
                    "error_message",
                )
            },
        ),
        (
            "Timeline",
            {"fields": ("started_at", "finished_at", "created_date", "updated_date")},
        ),
        ("Preview", {"fields": ("cues_preview",), "classes": ("collapse",)}),
    )

    @display(description="Cues Preview")
    def cues_preview(self, obj):
        if not obj.cues:
            return "No cues"
        preview = obj.cues[:3]
        html = "<ul style='margin:0;padding-left:20px;'>"
        for cue in preview:
            start = cue.get("start", 0)
            end = cue.get("end", 0)
            text = cue.get("text", "")
            html += f"<li><strong>[{start:.1f}s - {end:.1f}s]</strong>: {text[:100]}...</li>"
        html += "</ul>"
        return mark_safe(html)


# Site Configuration Admin (singleton)
@admin.register(SiteConfig)
class SiteConfigAdmin(ModelAdmin):
    list_display = ("__str__", "brand_name", "tagline", "modified_date")
    readonly_fields = ("modified_date",)

    fieldsets = (
        ("Brand", {"fields": ("brand_name", "tagline", "logo_url", "icon_url")}),
        ("Theme", {"fields": ("primary_color", "accent_color")}),
        ("Locales", {"fields": ("default_locale", "available_locales")}),
        ("Features", {"fields": ("features",)}),
        (
            "System",
            {"fields": ("modified_date",), "classes": ("collapse",)},
        ),
    )

    def has_add_permission(self, request):
        return not SiteConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
