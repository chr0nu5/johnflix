from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.models import (
    AISubtitleTrack,
    Content,
    Episode,
    Media,
    Movie,
    Season,
    Subtitle,
    SubtitleRealtime,
)
from core.tasks import generate_ai_subtitle_track, monitor_ai_subtitle_tracks_task
from core.test_mixins import CacheTestMixin


class AISubtitleApiTestCase(CacheTestMixin, TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="member", password="testpass123")
        self.admin = User.objects.create_superuser(
            username="admin",
            password="testpass123",
            email="admin@example.com",
        )

        self.movie = Movie.objects.create(
            title="Movie Realtime",
            duration=5400,
            hidden=False,
        )

        content = Content.objects.create(name="Show A")
        media = Media.objects.create(content=content, name="Show A", hidden=False)
        season = Season.objects.create(media=media, number=1, hidden=False)
        self.episode = Episode.objects.create(
            season=season,
            number=1,
            title="Episode One",
            duration=2400,
            hidden=False,
        )

    def test_get_realtime_status_does_not_dispatch_task(self):
        self.client.force_authenticate(user=self.user)
        with patch("core.tasks.generate_ai_subtitle_track.apply_async") as mocked_apply:
            response = self.client.get(
                reverse("realtime_subtitle_status", args=[self.movie.hash]),
                {"language": "pt"},
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "pending")
        mocked_apply.assert_not_called()

    def test_post_realtime_requires_admin(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            reverse("realtime_subtitle_status", args=[self.movie.hash]),
            {"language": "pt"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_post_movie_realtime_is_idempotent(self):
        self.client.force_authenticate(user=self.admin)
        mocked_task = Mock(id="task-123")
        with patch(
            "core.tasks.generate_ai_subtitle_track.apply_async",
            return_value=mocked_task,
        ) as mocked_apply:
            first = self.client.post(
                reverse("realtime_subtitle_status", args=[self.movie.hash]),
                {"language": "pt"},
                format="json",
            )
            second = self.client.post(
                reverse("realtime_subtitle_status", args=[self.movie.hash]),
                {"language": "pt"},
                format="json",
            )

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["status"], "queued")
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.data["status"], "queued")
        self.assertEqual(mocked_apply.call_count, 1)

    def test_post_episode_realtime_dispatches_episode_task(self):
        self.client.force_authenticate(user=self.admin)
        mocked_task = Mock(id="task-episode")
        with patch(
            "core.tasks.generate_ai_subtitle_track.apply_async",
            return_value=mocked_task,
        ) as mocked_apply:
            response = self.client.post(
                reverse("episode_realtime_subtitle_status", args=[self.episode.hash]),
                {"language": "pt"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "queued")
        self.assertEqual(mocked_apply.call_count, 1)
        dispatched_kwargs = mocked_apply.call_args.kwargs["kwargs"]
        self.assertEqual(dispatched_kwargs["content_type"], "episode")
        self.assertEqual(dispatched_kwargs["content_hash"], self.episode.hash)
        self.assertEqual(dispatched_kwargs["language"], "pt")

    def test_get_movie_realtime_falls_back_to_legacy_record(self):
        SubtitleRealtime.objects.create(
            movie=self.movie,
            language="pt",
            cues=[{"start": 0.0, "end": 1.0, "text": "legacy"}],
            status="completed",
            progress=100,
            duration=self.movie.duration,
            total_chunks=1,
            processed_chunks=1,
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get(
            reverse("realtime_subtitle_status", args=[self.movie.hash]),
            {"language": "pt"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "completed")
        self.assertEqual(response.data["track_status"], "completed")
        self.assertEqual(response.data["language"], "pt")
        self.assertEqual(len(response.data["cues"]), 1)
        self.assertTrue(
            AISubtitleTrack.objects.filter(
                movie=self.movie,
                language="pt",
                status="completed",
            ).exists()
        )

    def test_post_reuses_existing_subtitle_and_skips_ai_dispatch(self):
        subtitle = Subtitle.objects.create(
            language="pt",
            label="Portuguese",
            vtt="subtitles/movie_pt.vtt",
        )
        self.movie.subtitle = subtitle
        self.movie.save(update_fields=["subtitle"])

        self.client.force_authenticate(user=self.admin)
        with patch(
            "core.views.build_track_payload_from_existing_subtitle",
            return_value=([{"start": 0.0, "end": 1.0, "text": "ready"}], "url"),
        ), patch(
            "core.tasks.generate_ai_subtitle_track.apply_async"
        ) as mocked_apply:
            response = self.client.post(
                reverse("realtime_subtitle_status", args=[self.movie.hash]),
                {"language": "pt"},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "reused_existing")
        self.assertEqual(response.data["track_status"], "completed")
        mocked_apply.assert_not_called()


class AISubtitleTaskTestCase(CacheTestMixin, TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(
            title="Task Movie",
            duration=3600,
            hidden=False,
        )

    def test_task_reuses_existing_subtitle_without_openai(self):
        subtitle = Subtitle.objects.create(
            language="pt",
            label="Portuguese",
            vtt="subtitles/task_pt.vtt",
        )
        self.movie.subtitle = subtitle
        self.movie.save(update_fields=["subtitle"])

        with patch(
            "core.tasks.build_track_payload_from_existing_subtitle",
            return_value=([{"start": 0.0, "end": 1.0, "text": "cached"}], "url"),
        ), patch("openai.OpenAI") as mocked_openai:
            result = generate_ai_subtitle_track(
                content_type="movie",
                content_hash=self.movie.hash,
                language="pt",
            )

        self.assertEqual(result["status"], "reused_existing")
        mocked_openai.assert_not_called()
        track = AISubtitleTrack.objects.get(movie=self.movie, language="pt")
        self.assertEqual(track.status, "completed")
        self.assertEqual(track.source_type, "existing_subtitle")
        self.assertEqual(len(track.cues), 1)

    def test_task_returns_already_completed_for_cached_track(self):
        AISubtitleTrack.objects.create(
            movie=self.movie,
            content_type="movie",
            content_hash=self.movie.hash,
            language="pt",
            status="completed",
            progress=100,
            source_type="ai_generated",
            provider="openai",
            model="whisper-1",
            version="v2",
            duration=self.movie.duration,
            cues=[{"start": 0.0, "end": 1.0, "text": "done"}],
        )

        result = generate_ai_subtitle_track(
            content_type="movie",
            content_hash=self.movie.hash,
            language="pt",
        )
        self.assertEqual(result["status"], "already_completed")

    def test_monitor_marks_stale_processing_tracks_as_failed(self):
        track = AISubtitleTrack.objects.create(
            movie=self.movie,
            content_type="movie",
            content_hash=self.movie.hash,
            language="pt",
            status="processing",
            progress=30,
            source_type="ai_generated",
            provider="openai",
            model="whisper-1",
            version="v2",
            duration=self.movie.duration,
            cues=[],
        )
        stale_time = timezone.now() - timezone.timedelta(hours=2)
        AISubtitleTrack.objects.filter(id=track.id).update(updated_date=stale_time)

        result = monitor_ai_subtitle_tracks_task()
        track.refresh_from_db()

        self.assertEqual(result["status"], "ok")
        self.assertEqual(track.status, "failed")

    def test_failed_track_with_full_checkpoint_restarts_processing(self):
        AISubtitleTrack.objects.create(
            movie=self.movie,
            content_type="movie",
            content_hash=self.movie.hash,
            language="pt",
            status="failed",
            progress=100,
            duration=120,
            total_chunks=2,
            processed_chunks=2,
            source_type="ai_generated",
            provider="openai",
            model="whisper-1",
            version="v2",
            cues=[],
        )

        transcript = SimpleNamespace(
            segments=[
                SimpleNamespace(start=0.0, end=2.0, text="Primeira linha"),
                SimpleNamespace(start=2.0, end=4.0, text="Segunda linha"),
            ]
        )

        mocked_client = Mock()
        mocked_client.audio.transcriptions.create.return_value = transcript

        def _fake_subprocess_run(cmd, **kwargs):
            output_path = cmd[-1]
            with open(output_path, "wb") as out:
                out.write(b"0" * 2048)
            return SimpleNamespace(returncode=0, stderr="", stdout="")

        with patch(
            "core.tasks.resolve_target_media_url",
            return_value="https://example.com/video.mp4",
        ), patch(
            "core.tasks.resolve_target_duration",
            return_value=120.0,
        ), patch(
            "core.tasks.subprocess.run",
            side_effect=_fake_subprocess_run,
        ), patch(
            "openai.OpenAI",
            return_value=mocked_client,
        ), patch.dict(
            "os.environ",
            {
                "OPENAI_API_KEY": "sk-test",
                "AI_SUBTITLE_CHUNK_DURATION_SECONDS": "60",
                "AI_SUBTITLE_MIN_TOTAL_CUES": "1",
                "AI_SUBTITLE_MIN_SUCCESS_RATIO": "0.1",
            },
            clear=False,
        ):
            result = generate_ai_subtitle_track(
                content_type="movie",
                content_hash=self.movie.hash,
                language="pt",
            )

        self.assertEqual(result["status"], "success")
        self.assertEqual(mocked_client.audio.transcriptions.create.call_count, 2)

        track = AISubtitleTrack.objects.get(movie=self.movie, language="pt")
        self.assertEqual(track.status, "completed")
        self.assertEqual(track.processed_chunks, 2)
        self.assertGreaterEqual(len(track.cues), 2)
