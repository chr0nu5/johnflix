from django.contrib.auth import get_user_model
from rest_framework import serializers
from shared.helper import Helper
from shared.media import media_url

from .models import (
    AudioTrack,
    Content,
    Episode,
    Genre,
    Media,
    Movie,
    Photo,
    PhotoCollection,
    Playlist,
    Season,
    Subtitle,
    Tag,
)

User = get_user_model()
helper = Helper()


class ContentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Content
        fields = ["hash", "name", "hidden", "cover", "created_date", "modified_date"]
        read_only_fields = ["hash", "created_date", "modified_date"]


class GenreSerializer(serializers.ModelSerializer):
    cover = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return media_url(obj.cover.url)
        return None

    class Meta:
        model = Genre
        fields = [
            "hash",
            "name",
            "cover",
            "cover_credit",
            "hidden",
            "featured",
            "description",
            "order",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]


class TagSerializer(serializers.ModelSerializer):
    cover = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return media_url(obj.cover.url)
        return None

    class Meta:
        model = Tag
        fields = [
            "hash",
            "name",
            "cover",
            "hidden",
            "order",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]


class SubtitleSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    def get_url(self, obj):
        if obj.vtt:
            return media_url(obj.vtt.url)
        return None

    class Meta:
        model = Subtitle
        fields = [
            "id",
            "language",
            "label",
            "vtt",
            "url",
            "time_offset",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["id", "created_date", "modified_date"]


class AudioTrackSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    def get_url(self, obj):
        if obj.audio:
            return media_url(obj.audio.url)
        return None

    class Meta:
        model = AudioTrack
        fields = [
            "id",
            "language",
            "label",
            "url",
            "time_offset",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["id", "created_date", "modified_date"]


class MediaSerializer(serializers.ModelSerializer):
    genre = GenreSerializer(many=True, read_only=True)
    tag = TagSerializer(many=True, read_only=True)
    content = ContentSerializer(read_only=True)
    cover = serializers.SerializerMethodField()
    backdrop = serializers.SerializerMethodField()
    is_watchlist = serializers.SerializerMethodField()
    type = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return media_url(obj.cover.url)
        return None

    def get_backdrop(self, obj):
        if obj.backdrop:
            return media_url(obj.backdrop.url)
        return None

    def get_is_watchlist(self, obj):
        if hasattr(obj, "viewer_saved"):
            return obj.viewer_saved
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            from .models import WatchList

            return WatchList.objects.filter(user=request.user, media=obj).exists()
        return False

    def get_type(self, obj):
        return "media"

    class Meta:
        model = Media
        fields = [
            "hash",
            "type",
            "name",
            "content",
            "date",
            "genre",
            "tag",
            "cover",
            "backdrop",
            "description",
            "hidden",
            "metadata",
            "bypass_metadata",
            "tagline",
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
            "is_watchlist",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]


class SeasonSerializer(serializers.ModelSerializer):
    media = MediaSerializer(read_only=True)
    cover = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return media_url(obj.cover.url)
        return None

    class Meta:
        model = Season
        fields = [
            "hash",
            "media",
            "title",
            "number",
            "date",
            "cover",
            "description",
            "hidden",
            "tmdb_id",
            "episode_count",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]


class EpisodeSerializer(serializers.ModelSerializer):
    season = SeasonSerializer(read_only=True)
    tag = TagSerializer(many=True, read_only=True)
    subtitle = SubtitleSerializer(read_only=True)
    audio_tracks = AudioTrackSerializer(many=True, read_only=True)
    cover = serializers.SerializerMethodField()
    media = serializers.SerializerMethodField()
    is_watchlist = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return media_url(obj.cover.url)
        return None

    def get_media(self, obj):
        if obj.media:
            return media_url(obj.media.url)
        return None

    def get_is_watchlist(self, obj):
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            from .models import WatchList

            return WatchList.objects.filter(user=request.user, episode=obj).exists()
        return False

    class Meta:
        model = Episode
        fields = [
            "hash",
            "season",
            "number",
            "title",
            "tag",
            "subtitle",
            "audio_tracks",
            "cover",
            "media",
            "description",
            "views",
            "duration",
            "frames",
            "width",
            "height",
            "date",
            "hidden",
            "is_watchlist",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]


class MovieSerializer(serializers.ModelSerializer):
    genre = GenreSerializer(many=True, read_only=True)
    tag = TagSerializer(many=True, read_only=True)
    subtitle = SubtitleSerializer(read_only=True)
    audio_tracks = AudioTrackSerializer(many=True, read_only=True)
    cover = serializers.SerializerMethodField()
    backdrop = serializers.SerializerMethodField()
    media = serializers.SerializerMethodField()
    is_watchlist = serializers.SerializerMethodField()
    has_realtime_subtitle = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return media_url(obj.cover.url)
        return None

    def get_backdrop(self, obj):
        if obj.backdrop:
            return media_url(obj.backdrop.url)
        return None

    def get_media(self, obj):
        if obj.media:
            return media_url(obj.media.url)
        return None

    def get_is_watchlist(self, obj):
        if hasattr(obj, "viewer_saved"):
            return obj.viewer_saved
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            from .models import WatchList

            return WatchList.objects.filter(user=request.user, movie=obj).exists()
        return False

    def get_has_realtime_subtitle(self, obj):
        """Verifica se existe legenda em tempo real completa"""
        if hasattr(obj, "captions_ready"):
            return obj.captions_ready
        try:
            from .models import AISubtitleTrack

            if AISubtitleTrack.objects.filter(
                movie=obj, status="completed"
            ).exists():
                return True

            return obj.subtitle_realtime.status == "completed"
        except Exception:
            return False

    class Meta:
        model = Movie
        fields = [
            "hash",
            "title",
            "genre",
            "tag",
            "subtitle",
            "audio_tracks",
            "cover",
            "backdrop",
            "media",
            "description",
            "views",
            "duration",
            "frames",
            "width",
            "height",
            "date",
            "hidden",
            "metadata",
            "bypass_metadata",
            "tagline",
            "tmdb_rating",
            "tmdb_votes",
            "tmdb_popularity",
            "original_language",
            "budget",
            "is_watchlist",
            "has_realtime_subtitle",
            "revenue",
            "keywords",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]


class PlaylistSerializer(serializers.ModelSerializer):
    movies = MovieSerializer(many=True, read_only=True)
    series = MediaSerializer(many=True, read_only=True)

    class Meta:
        model = Playlist
        fields = [
            "hash",
            "name",
            "hidden",
            "cover",
            "movies",
            "series",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]

    def to_representation(self, instance):
        """Add presigned URL to cover"""
        data = super().to_representation(instance)

        # Add presigned URL for cover
        if data.get("cover"):
            data["cover"] = helper.create_presigned_url(data["cover"])

        return data


class PhotoSerializer(serializers.ModelSerializer):
    photo = serializers.SerializerMethodField()

    def get_photo(self, obj):
        if obj.photo:
            return helper.create_presigned_url(obj.photo.url)
        return None

    class Meta:
        model = Photo
        fields = ["id", "photo", "hidden", "created_date", "modified_date"]
        read_only_fields = ["id", "created_date", "modified_date"]


class PhotoCollectionSerializer(serializers.ModelSerializer):
    cover = serializers.SerializerMethodField()
    genre = GenreSerializer(many=True, read_only=True)
    tag = TagSerializer(many=True, read_only=True)
    photos = PhotoSerializer(many=True, read_only=True)
    photo_count = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return helper.create_presigned_url(obj.cover.url)
        return None

    def get_photo_count(self, obj):
        return obj.photos.count()

    class Meta:
        model = PhotoCollection
        fields = [
            "hash",
            "title",
            "description",
            "cover",
            "genre",
            "tag",
            "photos",
            "photo_count",
            "views",
            "hidden",
            "created_date",
            "modified_date",
        ]
        read_only_fields = ["hash", "created_date", "modified_date"]


class PhotoCollectionListSerializer(serializers.ModelSerializer):
    """Lighter serializer for listing galleries without all photos"""

    cover = serializers.SerializerMethodField()
    photo_count = serializers.SerializerMethodField()

    def get_cover(self, obj):
        if obj.cover:
            return helper.create_presigned_url(obj.cover.url)
        return None

    def get_photo_count(self, obj):
        return obj.photos.count()

    class Meta:
        model = PhotoCollection
        fields = [
            "hash",
            "title",
            "description",
            "cover",
            "photo_count",
            "views",
            "created_date",
        ]
        read_only_fields = ["hash", "created_date"]
