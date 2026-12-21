import json
import os
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from core.management.commands.media_pipeline import MediaPipeline
from core.models import Content, Episode, Media, Photo, PhotoCollection, Season
from core.tasks import (
    _acquire_pipeline_task_lock_file,
    _iter_subprocess_lines,
    _pipeline_stdout_line_is_noise,
    _resolve_media_pipeline_sources,
    run_media_pipeline_task,
    scan_media_uploads_task,
)


class MediaPipelineSidecarMatchingTests(TestCase):
    def setUp(self):
        self.pipeline = MediaPipeline(helper=SimpleNamespace())

    @override_settings(CONTENT_HASH_ANIME="", CONTENT_HASH_TVSHOWS="")
    def test_portable_library_defaults_do_not_duplicate_or_reuse_hidden_roots(self):
        Content.objects.create(name="TV Shows", hidden=True)
        first, _ = self.pipeline.get_or_create_media({"name": "First"})
        second, _ = self.pipeline.get_or_create_media({"name": "Second"})
        anime, _ = self.pipeline.get_or_create_media({"name": "Third", "is_anime": True})
        self.assertEqual(first.content, second.content)
        self.assertFalse(first.content.hidden)
        self.assertEqual(anime.content.name, "Animes")
        with self.settings(CONTENT_HASH_TVSHOWS=anime.content.hash):
            explicit, _ = self.pipeline.get_or_create_media({"name": "Fourth"})
            self.assertEqual(explicit.content, anime.content)
        with self.settings(CONTENT_HASH_TVSHOWS="missing"), self.assertRaises(CommandError):
            self.pipeline.get_or_create_media({"name": "Fifth"})

    def test_parenthesized_year_is_release_year_not_tag(self):
        metadata = self.pipeline.extract_metadata_from_filename(
            "Bleach - O Filme - The Diamond Dust Rebellion (2007).mp4"
        )

        self.assertEqual(
            metadata["title"], "Bleach - O Filme - The Diamond Dust Rebellion"
        )
        self.assertEqual(metadata["year"], 2007)
        self.assertEqual(metadata["tags"], [])

    def test_trailing_year_is_release_year_not_title(self):
        metadata = self.pipeline.extract_metadata_from_filename(
            "The Secret Agent 2025.mp4"
        )

        self.assertEqual(metadata["title"], "The Secret Agent")
        self.assertEqual(metadata["year"], 2025)
        self.assertEqual(metadata["tags"], [])

    def test_reconnect_db_closes_idle_connections_outside_a_transaction(self):
        connection = MagicMock()
        connection.in_atomic_block = False
        with patch(
            "core.management.commands.media_pipeline.close_old_connections"
        ) as close_old, patch(
            "core.management.commands.media_pipeline.connections"
        ) as connections:
            connections.all.return_value = [connection]
            self.pipeline.reconnect_db()
        close_old.assert_called_once()
        connection.close.assert_called_once()

    def test_reconnect_db_keeps_the_open_transaction(self):
        connection = MagicMock()
        connection.in_atomic_block = True
        with patch(
            "core.management.commands.media_pipeline.close_old_connections"
        ), patch(
            "core.management.commands.media_pipeline.connections"
        ) as connections:
            connections.all.return_value = [connection]
            self.pipeline.reconnect_db()
        connection.close.assert_not_called()

    def test_manual_parenthesized_tag_is_still_supported(self):
        metadata = self.pipeline.extract_metadata_from_filename(
            "Some Movie (Actor Name) {Action}.mp4"
        )

        self.assertEqual(metadata["title"], "Some Movie")
        self.assertIsNone(metadata["year"])
        self.assertEqual(metadata["tags"], ["Actor Name"])
        self.assertEqual(metadata["genres"], ["Action"])

    def test_parse_anime_info_supports_standard_episode_pattern(self):
        metadata = self.pipeline.parse_anime_info("Bleach.S01E01.mp4")

        self.assertEqual(metadata["anime_name"], "Bleach")
        self.assertEqual(metadata["season"], 1)
        self.assertEqual(metadata["episode"], 1)

    def test_parse_anime_info_supports_compact_episode_pattern(self):
        metadata = self.pipeline.parse_anime_info("Bleach.1x02.mp4")

        self.assertEqual(metadata["anime_name"], "Bleach")
        self.assertEqual(metadata["season"], 1)
        self.assertEqual(metadata["episode"], 2)

    def test_sidecar_matching_supports_language_suffixes(self):
        with tempfile.TemporaryDirectory() as source:
            video = os.path.join(source, "Bleach.S01E01.mp4")
            subtitle = os.path.join(source, "Bleach.S01E01.pt-BR.srt")
            audio_ja = os.path.join(source, "Bleach.S01E01.JP.m4a")
            audio_en = os.path.join(source, "Bleach.S01E01.EN.m4a")

            for path in (video, subtitle, audio_ja, audio_en):
                with open(path, "wb") as handle:
                    handle.write(b"data")

            self.assertEqual(self.pipeline.find_subtitle_file(video), subtitle)
            audio_files = self.pipeline.find_audio_files(video)

            self.assertEqual(audio_files, [audio_en, audio_ja])
            self.assertEqual(self.pipeline.parse_sidecar_language(audio_ja), ("ja", "Japanese"))
            self.assertEqual(self.pipeline.parse_sidecar_language(audio_en), ("en", "English"))

    def test_sidecar_matches_any_media_detects_attached_files(self):
        with tempfile.TemporaryDirectory() as source:
            video = os.path.join(source, "Bleach.S01E01.mp4")
            subtitle = os.path.join(source, "Bleach.S01E01.pt-BR.srt")
            standalone = os.path.join(source, "Unmatched.Movie.srt")

            media_paths = [video]

            self.assertTrue(
                self.pipeline.sidecar_matches_any_media(subtitle, media_paths)
            )
            self.assertFalse(
                self.pipeline.sidecar_matches_any_media(standalone, media_paths)
            )

    def test_strip_sidecar_language_suffix_keeps_media_identity(self):
        self.assertEqual(
            self.pipeline.strip_sidecar_language_suffix("Bleach.S01E01.JP.m4a"),
            "Bleach.S01E01.m4a",
        )
        self.assertEqual(
            self.pipeline.strip_sidecar_language_suffix("The Secret Agent 2025.pt-BR.srt"),
            "The Secret Agent 2025.srt",
        )

    def test_find_episode_matches_checks_duplicate_series_records(self):
        content = Content.objects.create(name="Anime")
        wrong_media = Media.objects.create(content=content, name="BLEACH")
        right_media = Media.objects.create(content=content, name="Bleach")
        Season.objects.create(media=wrong_media, number=1)
        season = Season.objects.create(media=right_media, number=6)
        episode = Episode.objects.create(
            season=season,
            number=3,
            title="Episode 3",
            media="bleach-s06e03.mp4",
        )

        matches = self.pipeline.find_episode_matches("Bleach", 6, 3)

        self.assertEqual([match.pk for match in matches], [episode.pk])


class MediaPipelinePhotoCollectionTests(TestCase):
    def test_existing_collection_is_hidden_by_import(self):
        collection = PhotoCollection.objects.create(
            title="Billie Eilish",
            hidden=False,
        )
        photo = Photo.objects.create(photo="photo.jpg", hidden=False)
        collection.photos.add(photo)

        with tempfile.TemporaryDirectory() as source:
            collection_path = os.path.join(source, "Billie Eilish")
            os.makedirs(collection_path)
            MediaPipeline(helper=SimpleNamespace()).process_photo_collection(
                collection_path
            )

        collection.refresh_from_db()
        photo.refresh_from_db()
        self.assertTrue(collection.hidden)
        self.assertTrue(photo.hidden)

    def test_new_collection_is_hidden_by_import(self):
        with tempfile.TemporaryDirectory() as source:
            collection_path = os.path.join(source, "New Gallery")
            os.makedirs(collection_path)
            MediaPipeline(helper=SimpleNamespace()).process_photo_collection(
                collection_path
            )

        collection = PhotoCollection.objects.get(title="New Gallery")
        self.assertTrue(collection.hidden)


class MediaPipelineAutoscanTaskTests(TestCase):
    def test_pipeline_task_overrides_short_global_time_limit(self):
        self.assertGreaterEqual(run_media_pipeline_task.time_limit, 60 * 60)
        self.assertGreaterEqual(run_media_pipeline_task.soft_time_limit, 30 * 60)
        self.assertLess(
            run_media_pipeline_task.soft_time_limit,
            run_media_pipeline_task.time_limit,
        )

    def test_task_lock_replaces_stale_run_lock(self):
        with tempfile.TemporaryDirectory() as state_dir:
            env = {"MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir}
            lock_path = os.path.join(state_dir, "run.lock")
            os.makedirs(state_dir, exist_ok=True)
            with open(lock_path, "w", encoding="utf-8") as handle:
                handle.write('{"started_at": 1, "status": "running"}')

            with patch.dict(os.environ, env, clear=False):
                acquired = _acquire_pipeline_task_lock_file(
                    {"started_at": time.time(), "status": "running"},
                    lock_ttl=30,
                )

            self.assertTrue(acquired)
            with open(lock_path, encoding="utf-8") as handle:
                refreshed_lock = json.load(handle)
            self.assertNotEqual(refreshed_lock["started_at"], 1)

    def test_task_lock_keeps_old_run_with_fresh_heartbeat(self):
        with tempfile.TemporaryDirectory() as state_dir:
            env = {"MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir}
            lock_path = os.path.join(state_dir, "run.lock")
            os.makedirs(state_dir, exist_ok=True)
            with open(lock_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "started_at": 1,
                        "heartbeat_at": time.time(),
                        "status": "running",
                    },
                    handle,
                )

            with patch.dict(os.environ, env, clear=False):
                acquired = _acquire_pipeline_task_lock_file(
                    {"started_at": time.time(), "status": "running"},
                    lock_ttl=30,
                )

            self.assertFalse(acquired)
            with open(lock_path, encoding="utf-8") as handle:
                existing_lock = json.load(handle)
            self.assertEqual(existing_lock["started_at"], 1)

    def test_task_lock_reclaims_run_after_missed_heartbeats(self):
        with tempfile.TemporaryDirectory() as state_dir:
            env = {
                "MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir,
                "MEDIA_PIPELINE_LOCK_STALE_SECONDS": "180",
            }
            lock_path = os.path.join(state_dir, "run.lock")
            os.makedirs(state_dir, exist_ok=True)
            with open(lock_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "started_at": time.time() - 10000,
                        "heartbeat_at": time.time() - 600,
                        "status": "running",
                    },
                    handle,
                )

            with patch.dict(os.environ, env, clear=False):
                acquired = _acquire_pipeline_task_lock_file(
                    {"started_at": time.time(), "status": "running"},
                    lock_ttl=60 * 60 * 6,
                )

            self.assertTrue(acquired)

    def test_task_lock_keeps_run_inside_heartbeat_grace(self):
        with tempfile.TemporaryDirectory() as state_dir:
            env = {
                "MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir,
                "MEDIA_PIPELINE_LOCK_STALE_SECONDS": "180",
            }
            lock_path = os.path.join(state_dir, "run.lock")
            started_at = time.time() - 10000
            os.makedirs(state_dir, exist_ok=True)
            with open(lock_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "started_at": started_at,
                        "heartbeat_at": time.time() - 90,
                        "status": "running",
                    },
                    handle,
                )

            with patch.dict(os.environ, env, clear=False):
                acquired = _acquire_pipeline_task_lock_file(
                    {"started_at": time.time(), "status": "running"},
                    lock_ttl=60 * 60 * 6,
                )

            self.assertFalse(acquired)
            with open(lock_path, encoding="utf-8") as handle:
                existing_lock = json.load(handle)
            self.assertEqual(existing_lock["started_at"], started_at)

    def test_resolve_media_pipeline_sources_supports_multi_source_env(self):
        with tempfile.TemporaryDirectory() as source_a, tempfile.TemporaryDirectory() as source_b:
            raw_sources = f"{source_a}, {source_b}\n{source_a}; {source_b}"
            with patch.dict(os.environ, {"MEDIA_PIPELINE_SOURCES": raw_sources}, clear=False):
                resolved = _resolve_media_pipeline_sources()

            self.assertEqual(
                resolved,
                [os.path.abspath(source_a), os.path.abspath(source_b)],
            )

    @patch("core.tasks.run_media_pipeline_task.delay")
    def test_scan_queues_media_pipeline_for_all_ready_sources(self, mocked_delay):
        with tempfile.TemporaryDirectory() as source_a, tempfile.TemporaryDirectory() as source_b, tempfile.TemporaryDirectory() as state_dir:
            media_a = os.path.join(source_a, "Movie A 2025.mp4")
            media_b = os.path.join(source_b, "Movie B 2025.mp4")

            for media_file in (media_a, media_b):
                with open(media_file, "wb") as handle:
                    handle.write(b"ready")
                old_timestamp = time.time() - 300
                os.utime(media_file, (old_timestamp, old_timestamp))

            mocked_delay.return_value = SimpleNamespace(id="task-123")

            env = {
                "MEDIA_PIPELINE_SOURCES": f"{source_a},{source_b}",
                "MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir,
                "MEDIA_PIPELINE_MIN_FILE_AGE_SECONDS": "10",
                "MEDIA_PIPELINE_STABLE_SCANS": "2",
                "MEDIA_PIPELINE_DISPATCH_LOCK_SECONDS": "30",
            }

            with patch.dict(os.environ, env, clear=False):
                first_scan = scan_media_uploads_task.run()
                second_scan = scan_media_uploads_task.run()

            self.assertEqual(first_scan["status"], "waiting_stability")
            self.assertEqual(second_scan["status"], "queued")
            self.assertEqual(mocked_delay.call_count, 1)
            self.assertEqual(
                mocked_delay.call_args.kwargs["source"],
                sorted([os.path.abspath(source_a), os.path.abspath(source_b)]),
            )

    @patch("core.tasks.run_media_pipeline_task.delay")
    def test_scan_queues_audio_only_sidecar(self, mocked_delay):
        with tempfile.TemporaryDirectory() as source, tempfile.TemporaryDirectory() as state_dir:
            audio_file = os.path.join(source, "Bleach.S06E03.JP.m4a")
            with open(audio_file, "wb") as handle:
                handle.write(b"ready")
            old_timestamp = time.time() - 300
            os.utime(audio_file, (old_timestamp, old_timestamp))

            mocked_delay.return_value = SimpleNamespace(id="task-456")

            env = {
                "MEDIA_PIPELINE_SOURCES": source,
                "MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir,
                "MEDIA_PIPELINE_MIN_FILE_AGE_SECONDS": "10",
                "MEDIA_PIPELINE_STABLE_SCANS": "1",
                "MEDIA_PIPELINE_DISPATCH_LOCK_SECONDS": "30",
            }

            with patch.dict(os.environ, env, clear=False):
                result = scan_media_uploads_task.run()

            self.assertEqual(result["status"], "queued")
            self.assertEqual(mocked_delay.call_count, 1)

    @patch("core.tasks.subprocess.Popen")
    def test_run_media_pipeline_task_executes_each_existing_source(self, mocked_popen):
        with tempfile.TemporaryDirectory() as source_a, tempfile.TemporaryDirectory() as state_dir:
            missing_source = os.path.join(source_a, "missing-subdir")
            mocked_process = SimpleNamespace(
                stdout=["ok\n"],
                wait=lambda: 0,
            )
            mocked_popen.return_value = mocked_process

            env = {
                "MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir,
                "MEDIA_PIPELINE_WORKING_DIR": "/tmp",
            }

            with patch.dict(os.environ, env, clear=False):
                result = run_media_pipeline_task.run(source=[source_a, missing_source])

            self.assertEqual(result["status"], "success")
            self.assertEqual(mocked_popen.call_count, 1)
            called_command = mocked_popen.call_args.args[0]
            self.assertIn("--source", called_command)
            self.assertIn(os.path.abspath(source_a), called_command)
            self.assertNotIn(os.path.abspath(missing_source), called_command)

    def test_upload_progress_is_not_treated_as_a_pipeline_event(self):
        self.assertTrue(
            _pipeline_stdout_line_is_noise(
                "/app/tmp/Wicker_720p.mp4  10 / 100.0  (10.00%)"
            )
        )
        self.assertFalse(
            _pipeline_stdout_line_is_noise(
                "  ✗ Database save failed: the connection is closed"
            )
        )

    @patch("core.tasks.subprocess.Popen")
    def test_run_media_pipeline_task_drops_upload_progress_from_the_log_tail(
        self, mocked_popen
    ):
        with tempfile.TemporaryDirectory() as source_dir, tempfile.TemporaryDirectory() as state_dir:
            mocked_popen.return_value = SimpleNamespace(
                stdout=[
                    "/app/tmp/Wicker_720p.mp4  10 / 100.0  (10.00%)\n",
                    "  ✓ Saved to database: Wicker (ID: 1)\n",
                ],
                wait=lambda: 0,
            )
            env = {
                "MEDIA_PIPELINE_SCAN_STATE_DIR": state_dir,
                "MEDIA_PIPELINE_WORKING_DIR": "/tmp",
            }
            with patch.dict(os.environ, env, clear=False):
                result = run_media_pipeline_task.run(source=[source_dir])

        self.assertEqual(result["status"], "success")
        tail = result["source_results"][0]["stdout_tail"]
        self.assertIn("Saved to database: Wicker", tail)
        self.assertNotIn("(10.00%)", tail)

    def test_subprocess_reader_splits_carriage_return_progress(self):
        process = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys; sys.stdout.buffer.write(b'keep\\rnoise (10.00%)\\n'); sys.stdout.buffer.flush()",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
        )
        lines = [
            line
            for line in _iter_subprocess_lines(process, lambda: None, tick_seconds=0.2)
            if not _pipeline_stdout_line_is_noise(line)
        ]
        self.assertEqual(process.wait(timeout=10), 0)
        self.assertEqual(lines, ["keep"])
