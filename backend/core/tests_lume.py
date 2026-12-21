import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from agent.views import get_user_context
from .discovery import collection_shelves
from .ingest import completed, stage_import
from .lume import intent
from .management.commands.media_pipeline import MediaPipeline, rendition_rates
from .models import Content, Episode, Genre, Media, Movie, MovieRevision, Progress, Season
from .test_mixins import CacheTestMixin


class LumeTests(CacheTestMixin, TestCase):
    def setUp(self):
        self.client = APIClient()
        self.viewer = User.objects.create_user("viewer")
        self.admin = User.objects.create_superuser("editor", email="editor@example.test")
        self.client.force_authenticate(user=self.viewer)
        self.movie = Movie.objects.create(title="Public", duration=3600, media="one.mp4")
        self.private = Movie.objects.create(title="Private", duration=30, media="two.mp4", hidden=True)
        self.url = f"/studio/movies/{self.movie.hash}/"

    def test_same_input_is_not_a_duplicate_in_another_library(self):
        self.private.source_sha256 = "a" * 64
        self.private.save(update_fields=["source_sha256"])
        metadata = {"title": "Private", "source_sha256": "a" * 64}
        self.assertIsNone(MediaPipeline.find_existing_movie(metadata))
        existing = MediaPipeline.find_existing_movie(dict(metadata, hidden=True))
        self.assertEqual(existing, self.private)

    def test_no_movie_is_skipped_for_its_title_or_duration_alone(self):
        pipeline = MediaPipeline(Mock())
        meta = dict(title=self.private.title, duration=self.private.duration, hidden=True)
        self.assertIsNone(pipeline.find_existing_movie(meta))
        first = pipeline.save_movie_to_db(dict(meta, media_url="a.mp4", source_sha256="a" * 64))
        second = pipeline.save_movie_to_db(dict(meta, media_url="b.mp4", source_sha256="b" * 64))
        self.assertEqual(len({self.private.pk, first.pk, second.pk}), 3)
        same = pipeline.save_movie_to_db(dict(meta, title="Renamed", source_sha256="b" * 64))
        self.assertEqual(same.pk, second.pk)
        self.assertEqual(Movie.objects.filter(hidden=True).count(), 3)

    def test_ingest_fingerprints_originals_before_conversion_and_preserves_both_libraries(self):
        helper = Mock()
        helper.upload_file.return_value = "stream.mp4"
        pipeline = MediaPipeline(helper, skip_metadata=True, output_mode="mp4")
        pipeline.extract_metadata_from_file_tags = Mock(return_value={})
        pipeline.extract_video_info = Mock(return_value=dict(duration=42, frames=25, width=640, height=360))
        pipeline.extract_cover_from_video = Mock(return_value=None)
        pipeline.upload_storyboard = Mock(return_value=None)
        pipeline.extract_embedded_subtitles = Mock(return_value=None)

        def normalize(filepath, directory):
            converted = Path(directory) / "normalized.mp4"
            converted.write_bytes(b"normalized")
            return str(converted)

        pipeline.convert_video = normalize
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"MEDIA_PIPELINE_SCAN_STATE_DIR": tmp}):
            pipeline.stage_dir = tmp
            for folder in ("movies", "hidden"):
                ids = []
                for i, data in enumerate((b"first", b"other", b"first")):
                    original = Path(tmp) / folder / str(i) / "Same.Title.2025.mp4"
                    original.parent.mkdir(parents=True)
                    original.write_bytes(data)
                    movie = pipeline.process_movie(original, tmp)
                    self.assertEqual(movie.hidden, folder == "hidden")
                    self.assertEqual(movie.source_sha256, hashlib.sha256(data).hexdigest())
                    self.assertTrue(completed(original))
                    self.assertEqual(original.read_bytes(), data)
                    ids.append(movie.pk)
                self.assertEqual(ids[0], ids[2])
                self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(pipeline.stats["imported"], 4)
        self.assertEqual(pipeline.stats["skipped"], 2)

    def test_shared_collections_are_loaded_in_four_queries(self):
        groups = [{"id": str(i), "title": "test", "movie_ids": [self.movie.pk, self.private.pk]} for i in range(12)]
        with patch("core.discovery.collections", return_value=groups), self.assertNumQueries(4):
            shelves = collection_shelves(self.viewer)
        self.assertEqual(len(shelves), 12)
        self.assertTrue(all(s["total"] == 1 and s["items"][0]["title"] == "Public" for s in shelves))

    def test_scope(self):
        self.assertEqual(self.client.get("/studio/").status_code, 403)
        self.assertEqual(self.client.post(self.url, {}).status_code, 403)
        url = "/discovery/session/?hidden=true"
        self.assertEqual([i["title"] for i in self.client.get(url).data["items"]], ["Public"])
        self.client.force_authenticate(user=self.admin)
        self.assertEqual([i["title"] for i in self.client.get(url).data["items"]], ["Private"])
        self.assertEqual(self.client.get(self.url + "?hidden=1").status_code, 404)

    def test_edit_restore_conflict_and_no_file_mutations(self):
        self.client.force_authenticate(user=self.admin)
        version = self.client.get(self.url).data["version"]
        change = {"fields": {"title": "New", "media": "", "hidden": True}, "version": version}
        first = self.client.post(self.url, change, format="json")
        self.assertEqual(first.status_code, 200)
        self.movie.refresh_from_db()
        self.assertEqual((self.movie.title, self.movie.media.name, self.movie.hidden), ("New", "one.mp4", False))
        self.assertEqual(self.client.post(self.url, change, format="json").status_code, 409)
        restored = self.client.post(self.url, {"restore": first.data["history"][0]["id"],
                                               "version": first.data["version"]}, format="json")
        self.assertEqual(restored.data["fields"]["title"], "Public")
        self.assertEqual(MovieRevision.objects.count(), 2)

    @override_settings(TMDB_API_KEY="fake")
    @patch("core.lume.requests.get")
    def test_preview_is_opt_in_and_private_titles_stay_local(self, get):
        self.client.force_authenticate(user=self.admin)
        route = f"/studio/movies/{self.private.hash}/preview/"
        self.assertEqual(self.client.post(route, {"hidden": True}, format="json").status_code, 403)
        get.assert_not_called()
        get.return_value.json.return_value = {"results": [{"id": 1, "title": "Suggestion"}]}
        response = self.client.post(self.url + "preview/", {}, format="json")
        self.assertEqual(response.data[0]["fields"]["title"], "Suggestion")
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Public")

    def test_save_selection_is_atomic_and_idempotent(self):
        url = "/discovery/save-selection/"
        bad = {"hashes": [self.movie.hash, self.private.hash]}
        self.assertEqual(self.client.post(url, bad, format="json").status_code, 404)
        for expected in (1, 0):
            result = self.client.post(url, {"hashes": [self.movie.hash, self.movie.hash]}, format="json")
            self.assertEqual(result.data["added"], expected)

    def test_taxonomy_rollback(self):
        self.client.force_authenticate(user=self.admin)
        genre = Genre.objects.create(name="Adventure")
        version = self.client.get(self.url).data["version"]
        change = {"version": version, "fields": {"genre": [genre.hash], "tag": ["unknown"]}}
        self.assertEqual(self.client.post(self.url, change, format="json").status_code, 400)
        self.assertFalse(self.movie.genre.exists())
        change["fields"].pop("tag")
        first = self.client.post(self.url, change, format="json").data
        self.assertEqual(first["fields"]["genre"], [genre.hash])
        self.client.post(self.url, {"version": first["version"], "restore": first["history"][0]["id"]}, format="json")
        self.assertFalse(self.movie.genre.exists())

    def test_time_mood_and_history(self):
        self.assertEqual(intent("uma comédia de 1h30 que nunca vi"), ("laugh", 90, True))
        comedy = Genre.objects.create(name="Comedy")
        self.movie.genre.add(comedy)
        long = Movie.objects.create(title="Long", duration=7200, media="long.mp4")
        long.genre.add(comedy)
        params = {"q": "comédia 90 min que nunca vi"}
        url = "/discovery/session/"
        self.assertEqual([i["hash"] for i in self.client.get(url, params).data["items"]], [self.movie.hash])
        Progress.objects.create(movie=self.movie, user=self.viewer, time=10)
        self.assertEqual(self.client.get(url, params).data["items"], [])
        self.assertEqual(self.client.get(url, {"minutes": "-1"}).status_code, 400)

    def test_feed_and_agent_filter_inherited_visibility(self):
        show = Media.objects.create(name="Series", content=Content.objects.create(name="Series"))
        season = Season.objects.create(media=show, number=1)
        for n in (1, 2):
            episode = Episode.objects.create(season=season, title=f"Part {n}", number=n, duration=360, media=f"e{n}.mp4")
            Progress.objects.create(episode=episode, user=self.viewer, time=55)
        Progress.objects.create(movie=self.private, user=self.viewer, time=10)
        url = "/home/feed/?hidden=true&limit=bad"
        data = self.client.get(url).data
        self.assertEqual([e["hash"] for e in data["rails"]["continue_watching"]], [episode.hash])
        route = "/discovery/session/?kind=episode&minutes=7"
        self.assertEqual(len(self.client.get(route).data["items"]), 1)
        season.hidden = True
        season.save()
        self.assertFalse(self.client.get(route).data["items"])
        self.assertEqual(get_user_context(self.viewer)["in_progress"], [])
        self.assertEqual(self.client.get(url).data["rails"]["continue_watching"], [])

    @override_settings(AI_SUBTITLE_GENERATION_ENABLED=False)
    @patch("core.tasks.generate_ai_subtitle_track.apply_async")
    def test_unavailable_generation_and_reuse_never_queue(self, queue):
        self.client.force_authenticate(user=self.admin)
        url = f"/movies/{self.movie.hash}/subtitle-realtime/"
        info = self.client.get(url, {"language": "pt"}).data
        self.assertFalse(info["generation_available"])
        self.assertFalse(info["reuse_available"])
        self.assertEqual(self.client.post(url, {"language": "pt"}).status_code, 503)
        self.assertEqual(self.client.post(url, {"language": "pt", "reuse_only": True}, format="json").status_code, 409)
        queue.assert_not_called()

    @override_settings(AI_SUBTITLE_MAX_MINUTES=30, AI_SUBTITLE_GENERATION_ENABLED=True)
    @patch("core.tasks.generate_ai_subtitle_track.apply_async")
    def test_budget_before_queue(self, queue):
        self.client.force_authenticate(user=self.admin)
        result = self.client.post(f"/movies/{self.movie.hash}/subtitle-realtime/", {"language": "pt"})
        self.assertEqual(result.status_code, 422)
        queue.assert_not_called()


class IngestTests(SimpleTestCase):
    def test_rates(self):
        data = "#EXT-X-TARGETDURATION:6\n#EXTINF:6,\n#EXT-X-BYTERANGE:300@1\n#EXTINF:6,\n#EXT-X-BYTERANGE:900@301"
        self.assertEqual(rendition_rates(data, 0), (1200, 800))
        self.assertEqual(rendition_rates("", 42), (42, 42))

    def test_copies_and_receipts(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"MEDIA_PIPELINE_SCAN_STATE_DIR": tmp}):
            original = Path(tmp) / "hidden" / "input.mp4"
            original.parent.mkdir()
            original.write_bytes(b"video")
            sub = original.with_suffix(".srt")
            sub.write_bytes(b"caption")
            pipeline = MediaPipeline(Mock())
            process = Mock()

            @stage_import
            def importer(instance, path):
                process()
                self.assertIn("hidden", Path(path).parts)
                self.assertNotEqual(Path(path), original)
                Path(path).unlink()
                Path(path).with_suffix(".srt").unlink()
                return True

            importer(pipeline, original)
            self.assertEqual(original.read_bytes(), b"video")
            self.assertEqual(sub.read_bytes(), b"caption")
            self.assertTrue(completed(original))
            importer(pipeline, original)
            process.assert_called_once()
            sub.write_bytes(b"new caption")
            importer(pipeline, original)
            self.assertEqual(process.call_count, 2)

    def test_working_directory_is_isolated_and_verify_preserves_paths(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"MEDIA_PIPELINE_SCAN_STATE_DIR": tmp}):
            source = Path(tmp) / "part.mp4"
            source.write_bytes(b"input")
            pipeline = MediaPipeline(Mock())

            @stage_import
            def importer(instance, filepath, metadata, working_dir):
                return filepath, metadata, working_dir

            staged, number, scratch = importer(pipeline, source, 1, working_dir=tmp)
            self.assertEqual(number, 1)
            self.assertNotEqual(tmp, scratch)
            self.assertFalse(Path(staged).exists())
            self.assertTrue(source.exists())
            pipeline.verify = True
            self.assertEqual(importer(pipeline, source, 1, tmp), (source, 1, tmp))

    def test_failure_is_retryable(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"MEDIA_PIPELINE_SCAN_STATE_DIR": tmp}):
            original = Path(tmp) / "input.mp4"
            original.write_bytes(b"video")
            pipeline = MediaPipeline(Mock())

            @stage_import
            def importer(instance, path):
                Path(path).unlink()
                instance.stats["failed"] += 1

            importer(pipeline, original)
            self.assertTrue(original.exists())
            self.assertFalse(completed(original))

    def test_skipping_without_a_confirmed_movie_keeps_the_input_pending(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"MEDIA_PIPELINE_SCAN_STATE_DIR": tmp}):
            original = Path(tmp) / "movie.mp4"
            original.write_bytes(b"video")

            @stage_import
            def process_movie(instance, path):
                instance.stats["skipped"] += 1
                return None

            process_movie(MediaPipeline(Mock()), original)
            self.assertFalse(completed(original))
            self.assertTrue(original.is_file())

    @patch("core.management.commands.media_pipeline.subprocess.run")
    def test_video_metadata_uses_ffprobe_without_parsing_human_output(self, run):
        run.return_value.stdout = (
            '{"streams":[{"width":1280,"height":534,"avg_frame_rate":"0/0",'
            '"r_frame_rate":"24000/1001"}],"format":{"duration":"6474.08"}}'
        )
        info = MediaPipeline(Mock()).extract_video_info("movie.mp4")
        self.assertEqual(info["duration"], 6474.08)
        self.assertEqual((info["width"], info["height"]), (1280, 534))
        self.assertAlmostEqual(info["frames"], 24000 / 1001)
        self.assertIn("V:0", run.call_args.args[0])

    @patch("core.management.commands.media_pipeline.subprocess.run")
    def test_bad_duration_is_an_error_not_a_successful_zero(self, run):
        pipeline = MediaPipeline(Mock())
        for duration in ("N/A", "0", "-1", "NaN", "Infinity"):
            run.return_value.stdout = '{"streams":[{}],"format":{"duration":"' + duration + '"}}'
            with self.assertRaisesRegex(ValueError, "duration"):
                pipeline.extract_video_info("bad.mp4")
