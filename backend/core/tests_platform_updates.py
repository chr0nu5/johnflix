from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from core.models import Content, Episode, Media, Movie, Playlist, Progress, Season, WatchList


class PlatformUpdatesTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("platform-user", password="x")
        cls.content = Content.objects.create(name="TV Shows")
        cls.media = Media.objects.create(
            content=cls.content,
            name="Resume Show",
            cover="covers/show.jpg",
            backdrop="backdrops/show.jpg",
        )
        cls.season = Season.objects.create(media=cls.media, number=1)
        cls.episode_one = Episode.objects.create(
            season=cls.season,
            number=1,
            title="Pilot",
            duration=100,
            media="videos/pilot.mp4",
        )
        cls.episode_two = Episode.objects.create(
            season=cls.season,
            number=2,
            title="Second",
            duration=100,
            media="videos/second.mp4",
        )
        cls.movie = Movie.objects.create(
            title="Recent Movie",
            duration=200,
            media="videos/movie.mp4",
        )
        cls.playlist = Playlist.objects.create(name="Favorites", user=cls.user)

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_media_detail_returns_latest_incomplete_episode(self):
        older = Progress.objects.create(
            user=self.user, episode=self.episode_one, time=42
        )
        completed = Progress.objects.create(
            user=self.user, episode=self.episode_two, time=98
        )
        Progress.objects.filter(pk=older.pk).update(
            modified_date=timezone.now() - timedelta(minutes=5)
        )
        Progress.objects.filter(pk=completed.pk).update(modified_date=timezone.now())

        response = self.client.get(f"/media/{self.media.hash}/")

        self.assertEqual(response.status_code, 200)
        resume = response.data["continue_watching"]
        self.assertEqual(resume["episode_hash"], self.episode_one.hash)
        self.assertEqual(resume["current_time"], 42)
        self.assertEqual((resume["season_number"], resume["episode_number"]), (1, 1))

    def test_series_watchlist_toggle_and_listing(self):
        url = f"/media/{self.media.hash}/toggle-watchlist/"

        added = self.client.post(url)
        listed = self.client.get("/watchlist/")

        self.assertEqual(added.status_code, 200)
        self.assertTrue(added.data["in_watchlist"])
        self.assertTrue(
            WatchList.objects.filter(user=self.user, media=self.media).exists()
        )
        self.assertEqual(listed.data["results"][0]["type"], "media")
        self.assertEqual(listed.data["results"][0]["hash"], self.media.hash)

        removed = self.client.post(url)
        self.assertFalse(removed.data["in_watchlist"])
        self.assertFalse(
            WatchList.objects.filter(user=self.user, media=self.media).exists()
        )

    def test_playlist_accepts_and_removes_series(self):
        add_url = f"/user/playlists/{self.playlist.hash}/add-media/"
        remove_url = f"/user/playlists/{self.playlist.hash}/remove-media/"

        added = self.client.post(
            add_url, {"media_hash": self.media.hash}, format="json"
        )
        detail = self.client.get(f"/user/playlists/{self.playlist.hash}/")

        self.assertEqual(added.status_code, 200)
        self.assertEqual(detail.data["series"][0]["hash"], self.media.hash)
        self.assertEqual(detail.data["series"][0]["type"], "media")

        removed = self.client.post(
            remove_url, {"media_hash": self.media.hash}, format="json"
        )
        self.assertEqual(removed.status_code, 200)
        self.assertFalse(self.playlist.series.filter(pk=self.media.pk).exists())

    def test_regular_user_cannot_add_hidden_series(self):
        hidden = Media.objects.create(
            content=self.content, name="Hidden Show", hidden=True
        )
        response = self.client.post(
            f"/user/playlists/{self.playlist.hash}/add-media/",
            {"media_hash": hidden.hash},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(self.playlist.series.filter(pk=hidden.pk).exists())

    def test_profile_activity_contains_movies_and_episodes(self):
        movie_progress = Progress.objects.create(
            user=self.user, movie=self.movie, time=100
        )
        episode_progress = Progress.objects.create(
            user=self.user, episode=self.episode_one, time=25
        )
        Progress.objects.filter(pk=movie_progress.pk).update(
            modified_date=timezone.now() - timedelta(minutes=5)
        )
        Progress.objects.filter(pk=episode_progress.pk).update(
            modified_date=timezone.now()
        )

        response = self.client.get("/profile/activity/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["type"] for item in response.data["results"]],
            ["episode", "movie"],
        )
        self.assertEqual(response.data["results"][0]["url"], f"/player/{self.episode_one.hash}")
        self.assertEqual(response.data["summary"]["titles_started"], 2)
        self.assertEqual(response.data["summary"]["series_started"], 1)
