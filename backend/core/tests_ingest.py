"""End-to-end boundaries for consuming new arrivals, with no live bucket."""
import hashlib
import io
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase

from core.ingest import completed, receipt_path, signature
from core.management.commands.media_pipeline import MediaPipeline
from core.models import Movie
from core.tasks import _safe_write_json, _save_scan_state


class Storage:
    bucket = "test"

    def __init__(self):
        self.s3 = self
        self.objects = {}
        self.videos = []
        self.truncate = False

    def upload_file(self, path, bucket=None, key=None, ExtraArgs=None, delete=True):
        if bucket:
            self.videos.append(key)
            self.objects[key] = (Path(path).read_bytes(), ExtraArgs["Metadata"])
        else:
            key = f"{len(self.objects)}{Path(path).suffix}"
            self.objects[key] = (Path(path).read_bytes(), {})
            if delete:
                Path(path).unlink()
        return key

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        data, meta = self.objects[Key]
        return {"ContentLength": len(data) - int(self.truncate), "Metadata": meta}

    def get_object(self, Bucket, Key, Range):
        return {"Body": io.BytesIO(self.objects[Key][0])}


class InboxTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "convert"
        self.work = self.root / "work"
        self.work.mkdir()
        self.movie = self.source / "movies" / "Test.Movie.2026.mp4"
        self.movie.parent.mkdir(parents=True)
        self.movie.write_bytes(b"original")
        self.storage = Storage()
        env = patch.dict(os.environ, {
            "MEDIA_PIPELINE_OUTPUT": "hls",
            "MEDIA_PIPELINE_SCAN_STATE_DIR": str(self.root / "state"),
            "MEDIA_PIPELINE_MIN_FILE_AGE_SECONDS": "0",
            "MEDIA_PIPELINE_STABLE_SCANS": "2",
        })
        env.start()
        self.addCleanup(env.stop)
        self.pipeline = MediaPipeline(self.storage, skip_metadata=True)
        self.pipeline.inbox = str(self.source)
        self.pipeline.stage_dir = str(self.work)
        self.pipeline.convert_video = Mock(side_effect=self.convert)
        self.pipeline.extract_metadata_from_file_tags = Mock(return_value={})
        self.pipeline.extract_video_info = Mock(return_value=dict(duration=10, frames=30, width=640, height=360))
        self.pipeline.extract_cover_from_video = Mock(return_value=None)
        self.pipeline.extract_embedded_subtitles = Mock(return_value=None)
        self.pipeline.upload_storyboard = Mock(return_value=None)

    def convert(self, filepath, directory):
        dest = Path(directory) / "normalized.mp4"
        dest.write_bytes(b"converted")
        return str(dest)

    def ingest(self, path=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.pipeline.process_movie(path or self.movie, str(self.work))

    def test_duplicate_across_libraries_shares_only_video_and_ignores_old_inputs(self):
        original = self.ingest()
        self.assertFalse(self.movie.exists())
        other = self.source / "hidden" / "Renamed.mp4"
        other.parent.mkdir()
        other.write_bytes(b"original")
        hidden = self.ingest(other)
        self.assertTrue(hidden.hidden)
        self.assertFalse(original.hidden)
        self.assertNotEqual(hidden.pk, original.pk)
        self.assertEqual(hidden.media.name, original.media.name)
        self.assertFalse(other.exists())
        other.write_bytes(b"original")
        self.assertEqual(self.ingest(other).pk, hidden.pk)
        self.assertFalse(other.exists())
        self.assertEqual(self.pipeline.convert_video.call_count, 2)
        self.assertEqual(len(self.storage.videos), 1)
        self.movie.write_bytes(b"original")
        _safe_write_json(receipt_path(self.movie), signature(self.movie))
        self.assertIsNone(self.ingest())
        self.pipeline.reprocess = True
        self.ingest()
        self.assertTrue(self.movie.exists())
        with patch("core.models.helper.delete_file") as delete:
            hidden.delete()
            delete.assert_not_called()

    def test_same_name_different_bytes_and_sidecars(self):
        first = self.ingest()
        self.movie.write_bytes(b"other")
        subtitle = self.movie.with_suffix(".srt")
        subtitle.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
        audio = self.movie.with_suffix(".pt.mp3")
        audio.write_bytes(b"audio")
        second = self.ingest()
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(len(self.storage.videos), 2)
        self.assertTrue(second.subtitle_id)
        self.assertEqual(second.audio_tracks.count(), 1)
        for path in (self.movie, subtitle, audio):
            self.assertFalse(path.exists())
        self.assertFalse(list(self.work.iterdir()))

    def test_db_rollback_after_upload_reuses_confirmed_object(self):
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                self.pipeline.process_movie(self.movie, str(self.work))
                self.assertTrue(self.movie.exists())
                transaction.set_rollback(True)
        self.assertFalse(Movie.objects.exists())
        self.assertFalse(completed(self.movie))
        self.assertTrue(self.movie.exists())
        self.ingest()
        self.assertFalse(self.movie.exists())
        self.assertEqual(len(self.storage.videos), 1)

    def test_failed_or_ambiguous_upload_and_truncated_remote_keep_input(self):
        with patch.object(self.storage, "head_object", side_effect=TimeoutError):
            self.assertIsNone(self.ingest())
            self.assertFalse(self.storage.videos)
        with patch.object(self.storage, "upload_file", side_effect=OSError):
            self.assertIsNone(self.ingest())
        self.storage.truncate = True
        self.assertIsNone(self.ingest())
        self.assertTrue(self.movie.exists())
        self.assertFalse(Movie.objects.exists())
        self.assertFalse(completed(self.movie))
        self.storage.truncate = False
        self.ingest()
        self.assertFalse(self.movie.exists())
        self.assertEqual(len(self.storage.videos), 1)

    def test_duplicate_requires_verified_remote_and_unchanged_path(self):
        saved = self.ingest()
        self.movie.write_bytes(b"original")
        self.storage.truncate = True
        self.ingest()
        self.assertTrue(self.movie.exists())
        self.storage.truncate = False
        del self.storage.objects[saved.media.name]
        self.ingest()
        self.assertTrue(self.movie.exists())
        self.assertFalse(completed(self.movie))
        self.assertEqual(len(self.storage.videos), 1)
        self.movie.write_bytes(b"different")
        with self.captureOnCommitCallbacks(execute=True):
            self.pipeline.process_movie(self.movie, str(self.work))
            self.movie.write_bytes(b"new arrival")
        self.assertEqual(self.movie.read_bytes(), b"new arrival")

    def test_legacy_duplicate_requires_actual_video_bytes(self):
        Movie.objects.create(title="Test", media="master.m3u8", source_sha256=hashlib.sha256(b"original").hexdigest())
        objects = self.storage.objects
        objects["master.m3u8"] = (b"#EXTM3U\nhttps://cdn/bucket/playlist.m3u8\n", {})
        objects["playlist.m3u8"] = (b"#EXTM3U\n#EXT-X-BYTERANGE:5@2\nhttps://cdn/bucket/segment.mp4\n#EXT-X-ENDLIST\n", {})
        objects["segment.mp4"] = (b"short", {})
        self.ingest()
        self.assertTrue(self.movie.exists())
        objects["segment.mp4"] = (b"complete", {})
        self.ingest()
        self.assertFalse(self.movie.exists())
        self.assertFalse(self.storage.videos)
        self.pipeline.convert_video.assert_not_called()

    def test_unstable_arrival_in_a_ready_batch_is_deferred(self):
        self.pipeline.stable_only = True
        self.assertIsNone(self.ingest())
        stat = self.movie.stat()
        state = {"size": stat.st_size, "mtime": stat.st_mtime, "inode": stat.st_ino, "stable_hits": 2}
        _save_scan_state(str(self.movie), state)
        self.ingest()
        self.assertFalse(self.movie.exists())
        self.movie.write_bytes(b"replacement")
        self.assertIsNone(self.ingest())
        self.assertTrue(self.movie.exists())

    def test_invalid_receipt_or_link_cannot_consume_prior_files(self):
        receipt = receipt_path(self.movie)
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text("{")
        with self.assertRaises(ValueError):
            self.ingest()
        link = self.movie.with_name("linked.mp4")
        link.symlink_to(self.movie)
        with self.assertRaises(ValueError):
            self.ingest(link)
        self.assertEqual(self.movie.read_bytes(), b"original")
        self.assertFalse(self.storage.videos)

    def test_resolution_change_is_rejected_before_upload(self):
        pipeline = MediaPipeline(self.storage)
        streams = [{"codec_type": "video", "width": 3840, "height": 2160, "index": 0}]
        with (
            patch.object(pipeline, "get_video_codec", return_value="hevc"),
            patch.object(pipeline, "get_video_streams", return_value=streams),
            patch.object(pipeline, "probe_video_dimensions", return_value=(1920, 1080)),
            patch("core.management.commands.media_pipeline.subprocess.run", return_value=Mock(returncode=0)),
        ):
            self.assertIsNone(pipeline.convert_video(str(self.movie), str(self.work)))
        self.assertFalse(self.storage.videos)

    @skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_real_command_preserves_nonstandard_resolution_under_legacy_hls_env(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=size=384x216:rate=24",
            "-t", "2", "-c:v", "mpeg4", str(self.movie),
        ], check=True)
        duplicate = self.movie.with_name("Duplicate.mp4")
        shutil.copyfile(self.movie, duplicate)
        for path in (self.movie, duplicate):
            stat = path.stat()
            _save_scan_state(str(path), {
                "size": stat.st_size, "mtime": stat.st_mtime, "inode": stat.st_ino, "stable_hits": 2,
            })
        with (
            patch("core.management.commands.media_pipeline.Helper", return_value=self.storage),
            self.captureOnCommitCallbacks(execute=True),
        ):
            call_command("media_pipeline", source=str(self.source), working_dir=str(self.work), skip_metadata=True, stable_only=True)
        self.assertEqual(len(self.storage.videos), 1)
        self.assertFalse(self.movie.exists())
        self.assertFalse(duplicate.exists())
        self.assertFalse(list(self.work.iterdir()))
        saved = Movie.objects.get()
        self.assertEqual((saved.width, saved.height), (384, 216))
        self.assertTrue(saved.media.name.endswith(".mp4"))
        self.assertFalse(any(k.endswith(".m3u8") for k in self.storage.objects))
