import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import models
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver
from django.utils.html import format_html
from moviepy import VideoFileClip
from shared.helper import Helper

helper = Helper()


class Content(models.Model):
    hash = models.CharField(max_length=36, unique=True)
    name = models.CharField(max_length=255)
    hidden = models.BooleanField(default=False)
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return False

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Content, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/content/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def get_cover(self):
        if self.cover:
            return format_html(
                "<img src='{}' width='100' />".format(
                    helper.create_presigned_url(self.cover.url)
                )
            )
        return ""

    def __str__(self):
        return "{}".format(self.name)

    class Meta:
        ordering = ["-created_date"]


@receiver(post_save, sender=Content, dispatch_uid="s3_upload")
def update_content(sender, instance, **kwargs):
    if instance.cover and "tmp" in instance.cover.url:
        path = "/app{}".format(instance.cover.url)
        path = helper.resize_image(path, 1280, crop=720)
        instance.cover = helper.upload_file(path)
        instance.save()


@receiver(pre_delete, sender=Content, dispatch_uid="s3_delete")
def delete_content(sender, instance, **kwargs):
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)


class Genre(models.Model):
    hash = models.CharField(max_length=36, unique=True)
    name = models.CharField(max_length=255)
    cover_credit = models.CharField(max_length=255, null=True, blank=True)
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    hidden = models.BooleanField(default=False)
    featured = models.BooleanField(default=False)
    description = models.TextField(null=True, blank=True)
    order = models.IntegerField(default=0, blank=True, null=True)
    tmdb_id = models.IntegerField(null=True, blank=True, unique=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return False

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Genre, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/genre/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def get_cover(self):
        if self.cover:
            return format_html(
                "<img src='{}' width='100' />".format(
                    helper.create_presigned_url(self.cover.url)
                )
            )
        return ""

    def __str__(self):
        return "{}".format(self.name)

    class Meta:
        ordering = ["-created_date"]
        verbose_name = "Genre"
        verbose_name_plural = "Genres"


@receiver(post_save, sender=Genre, dispatch_uid="s3_upload")
def update_genre(sender, instance, **kwargs):
    if instance.cover and "tmp" in instance.cover.url:
        # Get the file path - handle both /app/tmp/ and Django's temp uploads
        if instance.cover.url.startswith("/app/"):
            path = instance.cover.url
        else:
            # Django admin upload - file is in MEDIA_ROOT/tmp/
            path = instance.cover.path

        # Only resize if it's a valid local file
        try:
            path = helper.resize_image(path, 1280, crop=720)
            instance.cover = helper.upload_file(path, delete=True)
            instance.save()
        except Exception as e:
            # If resize/upload fails, keep original file
            print(f"Failed to process genre cover: {e}")


@receiver(pre_delete, sender=Genre, dispatch_uid="s3_delete")
def delete_genre(sender, instance, **kwargs):
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)


class Media(models.Model):
    content = models.ForeignKey(Content, on_delete=models.CASCADE)
    hash = models.CharField(max_length=36, unique=True)
    name = models.CharField(max_length=255)
    date = models.DateField(blank=True, null=True)
    genre = models.ManyToManyField(Genre, blank=True)
    tag = models.ManyToManyField("Tag", blank=True)
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    backdrop = models.FileField(
        upload_to=helper.get_file_path, blank=True, null=True, max_length=500
    )
    description = models.TextField(null=True, blank=True)
    hidden = models.BooleanField(default=False)
    metadata = models.BooleanField(default=False)
    bypass_metadata = models.BooleanField(default=False)
    # TMDB Metadata Fields for TV Series
    tmdb_id = models.IntegerField(null=True, blank=True, unique=True)
    tagline = models.CharField(max_length=500, null=True, blank=True)
    tmdb_rating = models.FloatField(null=True, blank=True)
    tmdb_votes = models.IntegerField(null=True, blank=True)
    tmdb_popularity = models.FloatField(null=True, blank=True)
    original_language = models.CharField(max_length=10, null=True, blank=True)
    first_air_date = models.DateField(blank=True, null=True)
    last_air_date = models.DateField(blank=True, null=True)
    number_of_seasons = models.IntegerField(null=True, blank=True)
    number_of_episodes = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=50, null=True, blank=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return model.objects.filter(user=user, media=self).exists()

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Media, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/media/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def get_cover(self):
        if self.cover:
            return format_html(
                "<img src='{}' width='100' />".format(
                    helper.create_presigned_url(self.cover.url)
                )
            )
        return ""

    def __str__(self):
        return "{}".format(self.name)

    class Meta:
        ordering = ["-created_date"]


@receiver(post_save, sender=Media, dispatch_uid="s3_upload")
def update_media(sender, instance, **kwargs):
    if instance.cover and "tmp" in instance.cover.url:
        path = "/app{}".format(instance.cover.url)
        path = helper.resize_image(path, 1280, crop=720)
        instance.cover = helper.upload_file(path)
        instance.save()


@receiver(pre_delete, sender=Media, dispatch_uid="s3_delete")
def delete_media(sender, instance, **kwargs):
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)


class Season(models.Model):
    media = models.ForeignKey(Media, on_delete=models.CASCADE)
    title = models.CharField(max_length=255, null=True, blank=True)
    hash = models.CharField(max_length=36, unique=True)
    number = models.IntegerField()
    date = models.DateField(blank=True, null=True)
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    description = models.TextField(null=True, blank=True)
    hidden = models.BooleanField(default=False)
    # TMDB Metadata Fields
    tmdb_id = models.IntegerField(null=True, blank=True)
    episode_count = models.IntegerField(null=True, blank=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return False

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Season, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/season/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def __str__(self):
        return "{} (S{})".format(
            self.media, "0{}".format(self.number) if self.number < 10 else self.number
        )

    class Meta:
        ordering = ["-created_date"]


class Tag(models.Model):
    hash = models.CharField(max_length=36, unique=True)
    name = models.CharField(max_length=255)
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    hidden = models.BooleanField(default=False)
    order = models.IntegerField(default=0, blank=True, null=True)
    tmdb_id = models.IntegerField(null=True, blank=True, unique=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return False

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Tag, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/tag/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def get_cover(self):
        if self.cover:
            return format_html(
                "<img src='{}' width='100' />".format(
                    helper.create_presigned_url(self.cover.url)
                )
            )
        return ""

    def __str__(self):
        return "{}".format(self.name)

    class Meta:
        ordering = ["-created_date"]
        verbose_name = "Tag"
        verbose_name_plural = "Tags"


@receiver(post_save, sender=Tag, dispatch_uid="s3_upload")
def update_tag(sender, instance, **kwargs):
    if instance.cover and "tmp" in instance.cover.url:
        # Get the file path - handle both /app/tmp/ and Django's temp uploads
        if instance.cover.url.startswith("/app/"):
            path = instance.cover.url
        else:
            # Django admin upload - file is in MEDIA_ROOT/tmp/
            path = instance.cover.path

        # Only resize if it's a valid local file
        try:
            path = helper.resize_image(path, 1280, crop=720)
            instance.cover = helper.upload_file(path, delete=True)
            instance.save()
        except Exception as e:
            # If resize/upload fails, keep original file
            print(f"Failed to process tag cover: {e}")


@receiver(pre_delete, sender=Tag, dispatch_uid="s3_delete")
def delete_tag(sender, instance, **kwargs):
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)


class Subtitle(models.Model):
    language = models.CharField(max_length=2)
    label = models.CharField(max_length=255)
    vtt = models.FileField(upload_to=helper.get_file_path)
    time_offset = models.FloatField(default=0.0, blank=True, null=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return False

    class Meta:
        ordering = ["-created_date"]


class AudioTrack(models.Model):
    language = models.CharField(max_length=10, default="und")
    label = models.CharField(max_length=255)
    audio = models.FileField(upload_to=helper.get_file_path, max_length=500)
    time_offset = models.FloatField(default=0.0, blank=True, null=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def __str__(self):
        return "{} ({})".format(self.label, self.language)

    class Meta:
        ordering = ["language", "label"]
        indexes = [
            models.Index(fields=["language"]),
        ]


@receiver(post_save, sender=AudioTrack, dispatch_uid="s3_audio_upload")
def update_audio_track(sender, instance, **kwargs):
    if instance.audio and "tmp" in instance.audio.url:
        path = "/app{}".format(instance.audio.url)
        instance.audio = helper.upload_file(path)
        instance.save()


@receiver(pre_delete, sender=AudioTrack, dispatch_uid="s3_audio_delete")
def delete_audio_track(sender, instance, **kwargs):
    if instance.audio and instance.audio.url:
        helper.delete_file(instance.audio.url)


@receiver(post_save, sender=Subtitle, dispatch_uid="s3_upload")
def update_subtitle(sender, instance, **kwargs):
    if instance.vtt and "tmp" in instance.vtt.url:
        path = "/app{}".format(instance.vtt.url)
        instance.vtt = helper.upload_file(path)
        instance.save()


@receiver(pre_delete, sender=Subtitle, dispatch_uid="s3_delete")
def delete_subtitle(sender, instance, **kwargs):
    if instance.vtt and instance.vtt.url:
        helper.delete_file(instance.vtt.url)


class Episode(models.Model):
    season = models.ForeignKey(Season, on_delete=models.CASCADE)
    hash = models.CharField(max_length=36, unique=True)
    number = models.IntegerField()
    title = models.CharField(max_length=255)
    tag = models.ManyToManyField(Tag, blank=True)
    subtitle = models.ForeignKey(
        Subtitle, on_delete=models.CASCADE, null=True, blank=True
    )
    audio_tracks = models.ManyToManyField(
        AudioTrack, blank=True, related_name="episodes"
    )
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    media = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    description = models.TextField(null=True, blank=True)
    views = models.IntegerField(default=0)
    storyboard = models.CharField(max_length=500, null=True, blank=True)
    duration = models.FloatField(default=0)
    frames = models.FloatField(default=0)
    width = models.FloatField(default=0)
    height = models.FloatField(default=0)
    date = models.DateField(blank=True, null=True)
    hidden = models.BooleanField(default=False)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        found = model.objects.filter(user=user, episode=self).count()
        return found > 0

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Episode, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/episode/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def get_cover(self):
        if self.cover:
            return format_html(
                "<img src='{}' width='100' />".format(
                    helper.create_presigned_url(self.cover.url)
                )
            )
        return ""

    def __str__(self):
        return "{}".format(self.title)

    class Meta:
        ordering = ["-created_date"]


@receiver(post_save, sender=Episode, dispatch_uid="s3_upload")
def update_episode(sender, instance, **kwargs):
    if instance.media and "tmp" in instance.media.url:
        path = "/app{}".format(instance.media.url)

        clip = VideoFileClip(path)

        instance.duration = clip.duration
        instance.frames = clip.fps
        width, height = clip.size

        instance.width = width
        instance.height = height

        frame = int(clip.duration - (clip.duration / 4))
        cover = helper.extract_frame(path, frame)

        instance.cover = helper.upload_file("/app/tmp/{}".format(cover))
        instance.media = helper.upload_file(path)
        instance.save()


def _delete_unshared_video(instance):
    # Identical inputs may have separate catalog entries (e.g. hidden and
    # public) that reference one video. Never break the remaining entries.
    for model in (Episode, Movie):
        refs = model.objects.filter(media=instance.media.name)
        if isinstance(instance, model):
            refs = refs.exclude(pk=instance.pk)
        if refs.exists():
            return
    helper.delete_file(instance.media.url)


@receiver(pre_delete, sender=Episode, dispatch_uid="s3_delete")
def delete_episode(sender, instance, **kwargs):
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)
    if instance.media:
        _delete_unshared_video(instance)


class Movie(models.Model):
    hash = models.CharField(max_length=36, unique=True)
    # Fingerprint of the original file, before remuxing or transcoding.
    source_sha256 = models.CharField(max_length=64, null=True, editable=False, db_index=True)
    title = models.CharField(max_length=255)
    genre = models.ManyToManyField(
        Genre,
        blank=True,
    )
    tag = models.ManyToManyField(
        Tag,
        blank=True,
    )
    subtitle = models.ForeignKey(
        Subtitle, on_delete=models.CASCADE, null=True, blank=True
    )
    audio_tracks = models.ManyToManyField(
        AudioTrack, blank=True, related_name="movies"
    )
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    backdrop = models.FileField(
        upload_to=helper.get_file_path, blank=True, null=True, max_length=500
    )
    media = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    description = models.TextField(null=True, blank=True)
    views = models.IntegerField(default=0)
    storyboard = models.CharField(max_length=500, null=True, blank=True)
    duration = models.FloatField(default=0)
    frames = models.FloatField(default=0)
    width = models.FloatField(default=0)
    height = models.FloatField(default=0)
    date = models.DateField(blank=True, null=True)
    hidden = models.BooleanField(default=False)
    metadata = models.BooleanField(default=False)
    bypass_metadata = models.BooleanField(default=False)
    # TMDB Metadata Fields
    tagline = models.CharField(max_length=500, null=True, blank=True)
    tmdb_rating = models.FloatField(null=True, blank=True)
    tmdb_votes = models.IntegerField(null=True, blank=True)
    tmdb_popularity = models.FloatField(null=True, blank=True)
    original_language = models.CharField(max_length=10, null=True, blank=True)
    budget = models.BigIntegerField(null=True, blank=True)
    revenue = models.BigIntegerField(null=True, blank=True)
    keywords = models.TextField(null=True, blank=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        found = model.objects.filter(user=user, movie=self).count()
        return found > 0

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Movie, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/movie/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def get_cover(self):
        if self.cover:
            return format_html(
                "<img src='{}' width='100' />".format(
                    helper.create_presigned_url(self.cover.url)
                )
            )
        return ""

    def __str__(self):
        return "{}".format(self.title)

    class Meta:
        ordering = ["-created_date"]
        verbose_name = "Movie"
        verbose_name_plural = "Movies"
        indexes = [
            models.Index(fields=["hidden", "-created_date"]),
            models.Index(fields=["hidden", "-views"]),
            models.Index(fields=["-date"]),
        ]


@receiver(post_save, sender=Movie, dispatch_uid="s3_upload")
def update_movie(sender, instance, **kwargs):
    if instance.media and "tmp" in instance.media.url:
        path = "/app{}".format(instance.media.url)

        clip = VideoFileClip(path)

        instance.duration = clip.duration
        instance.frames = clip.fps
        width, height = clip.size

        instance.width = width
        instance.height = height

        frame = int(clip.duration - (clip.duration / 4))
        cover = helper.extract_frame(path, frame)

        instance.cover = helper.upload_file("/app/tmp/{}".format(cover))
        instance.media = helper.upload_file(path)
        instance.save()

    if instance.cover and "tmp" in instance.cover.url:
        path = "/app{}".format(instance.cover.url)
        path = helper.resize_image(path, 1280, crop=720)
        instance.cover = helper.upload_file(path)
        instance.save()


@receiver(pre_delete, sender=Movie, dispatch_uid="s3_delete")
def delete_movie(sender, instance, **kwargs):
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)
    if instance.media:
        _delete_unshared_video(instance)


class Progress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    episode = models.ForeignKey(
        Episode, on_delete=models.CASCADE, blank=True, null=True
    )
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, blank=True, null=True)
    time = models.FloatField(blank=True, null=True, default=0)
    volume = models.FloatField(blank=True, null=True, default=1)
    speed = models.FloatField(blank=True, null=True, default=1)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return False

    def __str__(self):
        return "{}, {}".format(self.time, self.modified_date)

    class Meta:
        ordering = ["-created_date"]
        # Prevent duplicate progress entries for the same user+movie or user+episode
        constraints = [
            models.UniqueConstraint(
                fields=["user", "movie"],
                condition=models.Q(movie__isnull=False),
                name="unique_user_movie_progress",
            ),
            models.UniqueConstraint(
                fields=["user", "episode"],
                condition=models.Q(episode__isnull=False),
                name="unique_user_episode_progress",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "-modified_date"]),
            models.Index(fields=["user", "movie", "-modified_date"]),
            models.Index(fields=["user", "episode", "-modified_date"]),
        ]


class Photo(models.Model):
    photo = models.FileField(upload_to=helper.get_file_path)
    hidden = models.BooleanField(default=False)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    class Meta:
        ordering = ["-created_date"]


@receiver(post_save, sender=Photo, dispatch_uid="s3_upload")
def update_photo(sender, instance, **kwargs):
    if instance.photo and "tmp" in instance.photo.url:
        # Get the file path - handle both /app/tmp/ and Django's temp uploads
        if instance.photo.url.startswith("/app/"):
            path = instance.photo.url
        else:
            # Django admin upload - file is in MEDIA_ROOT/tmp/
            path = instance.photo.path

        # Upload to S3
        try:
            instance.photo = helper.upload_file(path, delete=True)
            instance.save()
        except Exception as e:
            # If upload fails, keep original file
            print(f"Failed to upload photo: {e}")


@receiver(pre_delete, sender=Photo, dispatch_uid="s3_delete")
def delete_photo(sender, instance, **kwargs):
    if instance.photo and instance.photo.url:
        helper.delete_file(instance.photo.url)


class PhotoCollection(models.Model):
    hash = models.CharField(max_length=36, unique=True)
    title = models.CharField(max_length=255)
    genre = models.ManyToManyField(Genre, blank=True)
    tag = models.ManyToManyField(Tag, blank=True)
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    photos = models.ManyToManyField(Photo, blank=True)
    description = models.TextField(null=True, blank=True)
    views = models.IntegerField(default=0)
    hidden = models.BooleanField(default=False)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def is_watchlist(self, user, model):
        return False

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(PhotoCollection, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/photo/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def __str__(self):
        return "{}".format(self.title)

    class Meta:
        ordering = ["-created_date"]


@receiver(post_save, sender=PhotoCollection, dispatch_uid="s3_upload")
def update_photocollection(sender, instance, **kwargs):
    if instance.cover and "tmp" in instance.cover.url:
        # Get the file path - handle both /app/tmp/ and Django's temp uploads
        if instance.cover.url.startswith("/app/"):
            path = instance.cover.url
        else:
            # Django admin upload - file is in MEDIA_ROOT/tmp/
            path = instance.cover.path

        # Only resize if it's a valid local file
        try:
            path = helper.resize_image(path, 1280, crop=720)
            instance.cover = helper.upload_file(path, delete=True)
            instance.save()
        except Exception as e:
            # If resize/upload fails, keep original file
            print(f"Failed to process photo collection cover: {e}")


@receiver(pre_delete, sender=PhotoCollection, dispatch_uid="s3_delete")
def delete_photocollection(sender, instance, **kwargs):
    instance.photos.all().delete()
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)


class WatchList(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    episode = models.ForeignKey(
        Episode, on_delete=models.CASCADE, blank=True, null=True
    )
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, blank=True, null=True)
    media = models.ForeignKey(
        Media, on_delete=models.CASCADE, blank=True, null=True
    )
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def __str__(self):
        return "{}, {}".format(self.user.first_name, self.modified_date)

    class Meta:
        ordering = ["-created_date"]
        indexes = [
            models.Index(fields=["user", "-created_date"]),
            models.Index(fields=["user", "movie"]),
            models.Index(fields=["user", "episode"]),
            models.Index(fields=["user", "media"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "media"],
                condition=models.Q(media__isnull=False),
                name="unique_user_media_watchlist",
            ),
        ]


class UserInteractionSignal(models.Model):
    """Tracks user interactions for recommendation quality and behavioral insights."""

    SIGNAL_CHOICES = [
        ("play_start", "Play Start"),
        ("watch_progress", "Watch Progress"),
        ("watch_completed", "Watch Completed"),
        ("watchlist_add", "Watchlist Add"),
        ("watchlist_remove", "Watchlist Remove"),
        ("recommendation_click", "Recommendation Click"),
        ("deck_like", "Explore Deck Like"),
        ("deck_skip", "Explore Deck Skip"),
        ("detail_view", "Detail View"),
        ("surprise_accept", "Surprise Accept"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, null=True, blank=True)
    media = models.ForeignKey(Media, on_delete=models.CASCADE, null=True, blank=True)
    episode = models.ForeignKey(
        Episode, on_delete=models.CASCADE, null=True, blank=True
    )
    signal_type = models.CharField(max_length=32, choices=SIGNAL_CHOICES)
    signal_value = models.FloatField(default=1.0)
    metadata = models.JSONField(default=dict, blank=True)
    created_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_date"]
        indexes = [
            models.Index(fields=["user", "signal_type", "-created_date"]),
            models.Index(fields=["user", "-created_date"]),
            models.Index(fields=["movie", "signal_type", "-created_date"]),
            models.Index(fields=["episode", "signal_type", "-created_date"]),
        ]


class WatchParty(models.Model):
    hash = models.CharField(max_length=36, unique=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, blank=True, null=True)
    playing = models.BooleanField(default=False)
    current_time = models.FloatField(default=0)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(WatchParty, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/watchparty/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def __str__(self):
        return "{}".format(self.user)

    class Meta:
        ordering = ["-created_date"]


class MessageWatchParty(models.Model):
    watch_party = models.ForeignKey(WatchParty, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    text = models.TextField(null=True, blank=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def __str__(self):
        return "{}".format(self.text)

    class Meta:
        ordering = ["created_date"]


class Playlist(models.Model):
    hash = models.CharField(max_length=36, unique=True)
    name = models.CharField(max_length=255)
    hidden = models.BooleanField(default=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, blank=True, null=True, related_name="playlists"
    )  # None = public playlist, with user = private playlist
    movies = models.ManyToManyField(Movie)
    series = models.ManyToManyField(Media, blank=True, related_name="playlists")
    cover = models.FileField(upload_to=helper.get_file_path, blank=True, null=True)
    created_date = models.DateTimeField(auto_now_add=True, blank=True, null=True)
    modified_date = models.DateTimeField(auto_now=True, blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid1())
        super(Playlist, self).save(*args, **kwargs)

    def link(self):
        return format_html(
            "<a target='_blank' href='{}/playlist/{}'>View</a>".format(
                settings.FRONTEND_URL, self.hash
            )
        )

    def get_cover(self):
        if self.cover:
            return format_html(
                "<img src='{}' width='100' />".format(
                    helper.create_presigned_url(self.cover.url)
                )
            )
        return ""

    def __str__(self):
        return "{}".format(self.name)

    class Meta:
        ordering = ["-created_date"]


@receiver(post_save, sender=Playlist, dispatch_uid="s3_upload")
def update_playlist(sender, instance, **kwargs):
    if instance.cover and "tmp" in instance.cover.url:
        path = "/app{}".format(instance.cover.url)
        path = helper.resize_image(path, 1280, crop=720)
        instance.cover = helper.upload_file(path)
        instance.save()


@receiver(pre_delete, sender=Playlist, dispatch_uid="s3_delete")
def delete_playlist(sender, instance, **kwargs):
    # Playlists don't have photos, only cover images
    if instance.cover and instance.cover.url:
        helper.delete_file(instance.cover.url)


class SubtitleRealtime(models.Model):
    """Legenda gerada por transcrição automática em tempo real usando Whisper API"""

    movie = models.OneToOneField(
        "Movie", on_delete=models.CASCADE, related_name="subtitle_realtime"
    )
    language = models.CharField(max_length=10, default="pt")

    # JSON com timeline de legendas
    # Format: [{"start": 0.5, "end": 3.2, "text": "Hello world"}, ...]
    cues = models.JSONField(default=list)

    # Status do processamento
    STATUS_CHOICES = [
        ("pending", "Pendente"),
        ("processing", "Processando"),
        ("completed", "Completo"),
        ("failed", "Falhou"),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    progress = models.IntegerField(default=0)  # 0-100
    error_message = models.TextField(blank=True)

    # Metadados
    duration = models.FloatField()  # duração total processada
    total_chunks = models.IntegerField(default=0)
    processed_chunks = models.IntegerField(default=0)

    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Subtitle RT for {self.movie.title} ({self.status})"

    class Meta:
        db_table = "subtitle_realtime"
        verbose_name = "Realtime Subtitle"
        verbose_name_plural = "Realtime Subtitles"


class AISubtitleTrack(models.Model):
    """Canonical AI subtitle track per content (movie/episode) and language."""

    CONTENT_TYPE_CHOICES = [
        ("movie", "Movie"),
        ("episode", "Episode"),
    ]
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("processing", "Processing"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]
    SOURCE_TYPE_CHOICES = [
        ("existing_subtitle", "Existing Subtitle"),
        ("ai_generated", "AI Generated"),
    ]

    content_type = models.CharField(max_length=16, choices=CONTENT_TYPE_CHOICES)
    content_hash = models.CharField(max_length=36, db_index=True)

    movie = models.ForeignKey(
        "Movie",
        on_delete=models.CASCADE,
        related_name="ai_subtitle_tracks",
        blank=True,
        null=True,
    )
    episode = models.ForeignKey(
        "Episode",
        on_delete=models.CASCADE,
        related_name="ai_subtitle_tracks",
        blank=True,
        null=True,
    )

    language = models.CharField(max_length=2, default="pt")
    cues = models.JSONField(default=list)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    progress = models.IntegerField(default=0)
    error_message = models.TextField(blank=True, default="")
    duration = models.FloatField(default=0.0)
    total_chunks = models.IntegerField(default=0)
    processed_chunks = models.IntegerField(default=0)

    source_type = models.CharField(
        max_length=32, choices=SOURCE_TYPE_CHOICES, default="ai_generated"
    )
    provider = models.CharField(max_length=32, default="openai")
    model = models.CharField(max_length=64, default="whisper-1")
    version = models.CharField(max_length=32, default="v2")

    started_at = models.DateTimeField(blank=True, null=True)
    finished_at = models.DateTimeField(blank=True, null=True)
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if self.movie_id and not self.episode_id:
            self.content_type = "movie"
            if self.movie and self.movie.hash:
                self.content_hash = self.movie.hash
        elif self.episode_id and not self.movie_id:
            self.content_type = "episode"
            if self.episode and self.episode.hash:
                self.content_hash = self.episode.hash

        if self.language:
            self.language = self.language.lower()[:2]

        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"AI Subtitle {self.content_type}:{self.content_hash} "
            f"[{self.language}] ({self.status})"
        )

    class Meta:
        db_table = "ai_subtitle_track"
        verbose_name = "AI Subtitle Track"
        verbose_name_plural = "AI Subtitle Tracks"
        constraints = [
            models.CheckConstraint(
                check=(
                    (models.Q(movie__isnull=False) & models.Q(episode__isnull=True))
                    | (models.Q(movie__isnull=True) & models.Q(episode__isnull=False))
                ),
                name="ai_subtitle_track_exactly_one_target",
            ),
            models.UniqueConstraint(
                fields=["movie", "language"],
                condition=models.Q(movie__isnull=False),
                name="uniq_ai_subtitle_track_movie_lang",
            ),
            models.UniqueConstraint(
                fields=["episode", "language"],
                condition=models.Q(episode__isnull=False),
                name="uniq_ai_subtitle_track_episode_lang",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "-updated_date"]),
            models.Index(fields=["content_type", "content_hash", "language"]),
        ]


class SiteConfig(models.Model):
    """Singleton site configuration (pk is always 1).

    Every field is an optional override for the corresponding
    settings/env value: empty values fall back to settings/env.
    """

    brand_name = models.CharField(max_length=100, blank=True, default="")
    tagline = models.CharField(max_length=255, blank=True, default="")
    logo_url = models.URLField(blank=True, default="")
    icon_url = models.URLField(blank=True, default="")
    primary_color = models.CharField(max_length=16, blank=True, default="")
    accent_color = models.CharField(max_length=16, blank=True, default="")
    default_locale = models.CharField(max_length=10, blank=True, default="")
    available_locales = models.JSONField(default=list, blank=True)
    features = models.JSONField(default=dict, blank=True)
    modified_date = models.DateTimeField(auto_now=True)

    @classmethod
    def _cache_key(cls):
        return f"{settings.CACHE_KEY_PREFIX}:siteconfig"

    @classmethod
    def get_solo(cls):
        key = cls._cache_key()
        config = cache.get(key)
        if config is None:
            config, _ = cls.objects.get_or_create(pk=1)
            cache.set(key, config, 60)
        return config

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete(self._cache_key())

    def __str__(self):
        return "Site Configuration"

    class Meta:
        verbose_name = "Site Configuration"
        verbose_name_plural = "Site Configuration"


class MovieRevision(models.Model):
    """An immutable change to editorial metadata, including restores."""
    movie = models.ForeignKey(Movie, related_name="revisions", on_delete=models.CASCADE)
    editor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    before = models.JSONField()
    after = models.JSONField()

    class Meta:
        ordering = ["-id"]


class ViewingPreference(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, null=True, blank=True)
    episode = models.ForeignKey(Episode, on_delete=models.CASCADE, null=True, blank=True)
    favorite = models.BooleanField(default=False)
    rating = models.SmallIntegerField(default=0)
    modified = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "movie"], name="one_preference_per_film"),
            models.UniqueConstraint(fields=["user", "episode"], name="one_preference_per_episode"),
            models.CheckConstraint(
                condition=(models.Q(movie__isnull=False, episode__isnull=True)
                           | models.Q(movie__isnull=True, episode__isnull=False)),
                name="one_preference_target",
            ),
            models.CheckConstraint(condition=models.Q(rating__in=(-1, 0, 1)), name="valid_preference_rating"),
        ]


class StudioChange(models.Model):
    kind = models.CharField(max_length=20)
    key = models.CharField(max_length=40)
    editor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["kind", "key", "-created"])]


class Intake(models.Model):
    """Operational receipt. No filesystem paths, bucket URLs or credentials."""
    digest = models.CharField(max_length=64, blank=True)
    filename = models.CharField(max_length=320)
    hidden = models.BooleanField()
    state = models.CharField(max_length=24)
    title_key = models.CharField(max_length=40, blank=True)
    byte_count = models.BigIntegerField(default=0)
    video_size = models.CharField(max_length=30, blank=True)
    remote_bytes = models.BigIntegerField(default=0)
    started = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["hidden", "-updated"])]


class CinemaEntry(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    hidden = models.BooleanField(default=False)
    category = models.CharField(max_length=16)
    key = models.CharField(max_length=64)
    data = models.JSONField(default=dict)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["owner", "hidden", "category", "key"], name="unique_cinema_entry"
        )]


class CinemaRoom(models.Model):
    code = models.CharField(primary_key=True, max_length=16)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    guest = models.ForeignKey(User, null=True, on_delete=models.CASCADE, related_name="+")
    purpose = models.CharField(max_length=10)
    expires = models.DateTimeField(db_index=True)
    data = models.JSONField(default=dict)


class Dialogue(models.Model):
    content_hash = models.CharField(max_length=36, db_index=True)
    kind = models.CharField(max_length=8)
    start = models.FloatField()
    end = models.FloatField()
    text = models.TextField()
    language = models.CharField(max_length=15)
    track = models.CharField(max_length=80)

    class Meta:
        indexes = [models.Index(fields=["content_hash", "start"])]


class PlaybackSample(models.Model):
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    hidden = models.BooleanField()
    content_hash = models.CharField(max_length=36)
    client = models.CharField(max_length=12)
    media_format = models.CharField(max_length=6)
    startup_ms = models.PositiveIntegerField(null=True)
    stalled_ms = models.PositiveIntegerField(default=0)
    played_ms = models.PositiveIntegerField(default=0)
    failed = models.BooleanField(default=False)
    surface = models.CharField(max_length=20, blank=True)
