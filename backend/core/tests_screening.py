import shutil
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch
from django.core.management import call_command

from django.contrib.auth.models import User
from django.test import TestCase, SimpleTestCase
from rest_framework.test import APIClient
from PIL import Image

from .models import Content, Episode, Genre, Media, Movie, Progress, Season, ViewingPreference, WatchList
from .storyboards import create_storyboard
from .recommendation import RecommendationEngine
from .test_mixins import CacheTestMixin


class ExperienceTests(CacheTestMixin, TestCase):
    def setUp(self):
        self.client = APIClient()
        self.viewer = User.objects.create_user("reader")
        self.client.force_authenticate(self.viewer)
        self.movie = Movie.objects.create(title="Movie", duration=2400, media="movie.mp4", storyboard="grid.jpg")
        self.other = Movie.objects.create(title="Other", media="other.mp4")
        self.private = Movie.objects.create(title="Private", hidden=True, media="other.mp4")
        self.section = Content.objects.create(name="Courses")
        self.series = Media.objects.create(name="Series", content=self.section)
        self.season = Season.objects.create(media=self.series, number=1)
        self.episode = Episode.objects.create(
            title="Start", number=1, season=self.season, duration=1200, media="episode.mp4"
        )
        genre = Genre.objects.create(name="Drama")
        for obj in (self.movie, self.other, self.private, self.series):
            obj.genre.add(genre)
        self.url = f"/screening/{self.movie.hash}/"

    @patch("core.management.commands.build_storyboard.create_storyboard", return_value="grid.jpg")
    def test_backfill_is_opt_in_and_preserves_existing_media(self, create):
        with TemporaryDirectory() as root:
            path = Path(root) / "other.mp4"
            path.touch()
            self.other.duration = 300
            self.other.save()
            args = ["build_storyboard", "--hash", self.other.hash, "--source", str(path)]
            call_command(*args, "--dry-run")
            create.assert_not_called()
            call_command(*args)
            call_command(*args)
            create.assert_called_once()
            self.other.refresh_from_db()
            self.assertEqual((self.other.storyboard, self.other.media.name), ("grid.jpg", "other.mp4"))

    def test_screening_does_not_record_views(self):
        Progress.objects.create(user=self.viewer, movie=self.movie, time=73)
        result = self.client.get(self.url).data
        self.assertTrue(result["storyboard"].endswith("grid.jpg"))
        self.assertEqual(result["progress"]["time"], 73)
        self.assertFalse(result["favorite"])
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.views, 0)
        self.assertFalse(ViewingPreference.objects.exists())

    def test_preference_is_per_account_toggle_and_distinct_from_bookmark(self):
        for change in [{"favorite": True}, {"rating": 1}, {"rating": -1}]:
            result = self.client.post(self.url, change, format="json")
            self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data, {"favorite": True, "rating": -1})
        self.assertEqual(ViewingPreference.objects.count(), 1)
        self.assertEqual(self.client.get("/favorites/").data["results"][0]["hash"], self.movie.hash)
        self.assertEqual(self.client.get("/watchlist/").data["count"], 0)
        self.client.force_authenticate(User.objects.create_user("other"))
        self.assertEqual(self.client.get("/favorites/").data["count"], 0)
        self.assertEqual(self.client.get(self.url).data["rating"], 0)
        self.client.force_authenticate(self.viewer)
        self.client.post(self.url, {"favorite": False, "rating": 0}, format="json")
        self.assertEqual(self.client.get("/favorites/").data["count"], 0)

    def test_votes_change_suggestions_and_cancel_cleanly(self):
        def score():
            return RecommendationEngine(self.viewer)._get_signal_scores({self.other.pk}).get(self.other.pk, 0)

        for url in (self.url, f"/screening/{self.episode.hash}/"):
            for rating in (1, -1, 0):
                self.client.post(url, {"rating": rating}, format="json")
                self.assertEqual(score(), rating)

    def test_library_listing_does_not_query_per_series(self):
        for n in range(4):
            series = Media.objects.create(name=f"Title {n}", content=self.section)
            season = Season.objects.create(media=series, number=1)
            Episode.objects.create(title="Part", number=1, season=season, duration=300, media="part.mp4")
        with self.assertNumQueries(8):
            result = self.client.get(f"/contents/{self.section.hash}/media/all/")
        self.assertEqual(result.data["count"], 5)
        self.assertTrue(all(item["preview_episode"]["hash"] for item in result.data["results"]))

    def test_validation_and_visibility(self):
        for bad in [{"rating": True}, {"rating": 2}, {"favorite": "false"}, {}]:
            self.assertEqual(self.client.post(self.url, bad, format="json").status_code, 400)
        self.assertEqual(self.client.get(f"/screening/{self.private.hash}/?hidden=true").status_code, 404)
        self.assertEqual(self.client.get(f"/discovery/network/?hash={self.private.hash}").status_code, 404)
        self.section.hidden = True
        self.section.save()
        self.assertEqual(self.client.get(f"/screening/{self.episode.hash}/").status_code, 404)
        self.assertEqual(self.client.get("/discovery/libraries/").data["libraries"], [])

    def test_show_and_watchlist_filters(self):
        WatchList.objects.create(user=self.viewer, episode=self.episode)
        WatchList.objects.create(user=self.viewer, media=self.series)
        WatchList.objects.create(user=self.viewer, movie=self.movie)
        self.assertEqual(self.client.get("/watchlist/?type=episode").data["count"], 1)
        self.assertEqual(self.client.get("/watchlist/?type=media").data["results"][0]["duration"], 1200)
        url = f"/screening/{self.episode.hash}/"
        self.assertEqual(self.client.get(url).data["series_hash"], self.series.hash)
        self.assertEqual(self.client.post(url, {"favorite": True}, format="json").status_code, 200)
        self.assertEqual(self.client.get("/favorites/").data["results"][0]["type"], "episode")

    def test_film_search_ranks_titles_above_synopses(self):
        Movie.objects.create(title="Another", description="A movie", media="a.mp4")
        Movie.objects.create(title="A movie about winter", media="b.mp4")
        rows = self.client.get("/movies/?search=movie&ordering=relevance").data["results"]
        self.assertEqual([item["title"] for item in rows], ["Movie", "A movie about winter", "Another"])

    def test_network_deduplicates_encodes_without_changing_catalog(self):
        second = Movie.objects.create(title=self.movie.title, media="another.mp4")
        second.genre.set(self.movie.genre.all())
        data = self.client.get(f"/discovery/network/?hash={self.movie.hash}").data
        self.assertFalse(any(item["title"] == self.movie.title for item in data["neighbors"]))
        self.assertTrue(Movie.objects.filter(pk=second.pk).exists())

    def test_network_can_traverse_movies_shows_and_episodes(self):
        data = self.client.get(f"/discovery/network/?hash={self.movie.hash}").data
        self.assertEqual({i["hash"] for i in data["neighbors"]}, {self.other.hash, self.series.hash})
        self.assertIn("Drama", data["neighbors"][0]["connections"])
        for key in (self.episode.hash, self.series.hash):
            data = self.client.get(f"/discovery/network/?hash={key}").data
            self.assertEqual(data["center"]["hash"], self.series.hash)
        shelves = self.client.get("/discovery/libraries/").data["libraries"]
        self.assertEqual(shelves[0]["items"][0]["preview_episode"]["hash"], self.episode.hash)


class SheetTests(SimpleTestCase):
    @skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
    def test_local_render_without_storage(self):
        def inspect(path, delete):
            with Image.open(path) as sheet:
                self.assertEqual(sheet.size, (1040, 468))
                self.assertNotEqual(sheet.crop((0, 0, 208, 117)).tobytes(), sheet.crop((832, 351, 1040, 468)).tobytes())
            return "key.jpg"

        with TemporaryDirectory() as root:
            src = str(Path(root) / "sample.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=5",
                            "-g", "5", src], check=True)
            self.assertEqual(create_storyboard(src, 5, inspect), "key.jpg")
