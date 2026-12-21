"""Unit tests for the HLS helpers used by the media pipeline."""

import os
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from core.management.commands.media_pipeline import (
    MediaPipeline,
    build_ladder,
    build_master_playlist,
    resolve_hls_renditions,
    rewrite_rendition_playlist,
)

# Real ffmpeg 7.x output shape for -hls_segment_type fmp4 -hls_flags single_file
SINGLE_FILE_PLAYLIST = (
    "#EXTM3U\n"
    "#EXT-X-VERSION:7\n"
    "#EXT-X-TARGETDURATION:5\n"
    "#EXT-X-MEDIA-SEQUENCE:0\n"
    "#EXT-X-PLAYLIST-TYPE:VOD\n"
    '#EXT-X-MAP:URI="video_480p.mp4",BYTERANGE="1359@0"\n'
    "#EXTINF:5.000000,\n"
    "#EXT-X-BYTERANGE:111566@1359\n"
    "video_480p.mp4\n"
    "#EXT-X-ENDLIST\n"
)

SEGMENT_URL = "https://cdn.example.com/bucket/abc-123.mp4"


class BuildLadderTests(SimpleTestCase):
    def test_ladder_limited_to_source_height(self):
        self.assertEqual(build_ladder(720, [1080, 720, 480]), [720, 480])

    def test_full_ladder_for_tall_source(self):
        self.assertEqual(build_ladder(2160, [1080, 720, 480]), [1080, 720, 480])

    def test_exact_match_is_kept(self):
        self.assertEqual(build_ladder(480, [1080, 720, 480]), [480])

    def test_small_source_is_kept_without_upscaling(self):
        self.assertEqual(build_ladder(360, [1080, 720, 480]), [360])

    def test_unknown_source_height_falls_back_to_smallest(self):
        self.assertEqual(build_ladder(0, [1080, 720, 480]), [480])
        self.assertEqual(build_ladder(None, [1080, 720, 480]), [480])

    def test_empty_renditions_returns_empty_ladder(self):
        self.assertEqual(build_ladder(1080, []), [])
        self.assertEqual(build_ladder(1080, None), [])

    def test_renditions_are_deduped_and_sorted_descending(self):
        self.assertEqual(build_ladder(1080, [480, 1080, 720, 720]), [1080, 720, 480])

    def test_invalid_rendition_values_are_ignored(self):
        self.assertEqual(build_ladder(1080, ["720", "junk", None, -1, 480]), [720, 480])


class ResolveHlsRenditionsTests(SimpleTestCase):
    def test_parses_csv_string(self):
        self.assertEqual(resolve_hls_renditions("1080,720,480"), [1080, 720, 480])

    def test_tolerates_spaces_and_junk(self):
        self.assertEqual(resolve_hls_renditions(" 1080 , abc, 720 ,,480 "), [1080, 720, 480])

    def test_dedupes_and_drops_non_positive(self):
        self.assertEqual(resolve_hls_renditions("720,720,0,-480"), [720])


class RewriteRenditionPlaylistTests(SimpleTestCase):
    def test_segment_uri_lines_are_replaced(self):
        result = rewrite_rendition_playlist(SINGLE_FILE_PLAYLIST, SEGMENT_URL)
        self.assertNotIn("video_480p.mp4", result)
        self.assertIn(f"\n{SEGMENT_URL}\n", result)

    def test_map_uri_replaced_and_map_byterange_preserved(self):
        result = rewrite_rendition_playlist(SINGLE_FILE_PLAYLIST, SEGMENT_URL)
        self.assertIn(
            f'#EXT-X-MAP:URI="{SEGMENT_URL}",BYTERANGE="1359@0"',
            result,
        )

    def test_segment_byterange_lines_preserved(self):
        result = rewrite_rendition_playlist(SINGLE_FILE_PLAYLIST, SEGMENT_URL)
        self.assertIn("#EXT-X-BYTERANGE:111566@1359", result)

    def test_header_and_footer_tags_untouched(self):
        result = rewrite_rendition_playlist(SINGLE_FILE_PLAYLIST, SEGMENT_URL)
        for tag in (
            "#EXTM3U",
            "#EXT-X-VERSION:7",
            "#EXT-X-TARGETDURATION:5",
            "#EXT-X-PLAYLIST-TYPE:VOD",
            "#EXTINF:5.000000,",
            "#EXT-X-ENDLIST",
        ):
            self.assertIn(tag, result)

    def test_multiple_segment_lines_all_replaced(self):
        playlist = (
            "#EXTM3U\n"
            '#EXT-X-MAP:URI="seg.mp4",BYTERANGE="800@0"\n'
            "#EXTINF:6.0,\n"
            "#EXT-X-BYTERANGE:1000@800\n"
            "seg.mp4\n"
            "#EXTINF:4.0,\n"
            "#EXT-X-BYTERANGE:900@1800\n"
            "seg.mp4\n"
            "#EXT-X-ENDLIST\n"
        )
        result = rewrite_rendition_playlist(playlist, SEGMENT_URL)
        self.assertEqual(result.count(SEGMENT_URL), 3)  # MAP + 2 segment lines
        self.assertNotIn("seg.mp4", result)
        self.assertIn("#EXT-X-BYTERANGE:1000@800", result)
        self.assertIn("#EXT-X-BYTERANGE:900@1800", result)

    def test_ends_with_newline(self):
        result = rewrite_rendition_playlist(SINGLE_FILE_PLAYLIST, SEGMENT_URL)
        self.assertTrue(result.endswith("\n"))


class BuildMasterPlaylistTests(SimpleTestCase):
    def test_master_playlist_is_well_formed(self):
        entries = [
            {
                "bandwidth": 2500000,
                "width": 1280,
                "height": 720,
                "codecs": "avc1.64001f,mp4a.40.2",
                "url": "https://cdn.example.com/bucket/720.m3u8",
            },
            {
                "bandwidth": 1200000,
                "width": 854,
                "height": 480,
                "codecs": "avc1.64001f,mp4a.40.2",
                "url": "https://cdn.example.com/bucket/480.m3u8",
            },
        ]
        result = build_master_playlist(entries)
        lines = result.strip().splitlines()

        self.assertEqual(lines[0], "#EXTM3U")
        self.assertEqual(lines[1], "#EXT-X-VERSION:7")
        self.assertEqual(
            lines[2],
            "#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,"
            'CODECS="avc1.64001f,mp4a.40.2"',
        )
        self.assertEqual(lines[3], "https://cdn.example.com/bucket/720.m3u8")
        self.assertEqual(
            lines[4],
            "#EXT-X-STREAM-INF:BANDWIDTH=1200000,RESOLUTION=854x480,"
            'CODECS="avc1.64001f,mp4a.40.2"',
        )
        self.assertEqual(lines[5], "https://cdn.example.com/bucket/480.m3u8")
        self.assertTrue(result.endswith("\n"))

    def test_stream_inf_precedes_each_uri(self):
        entries = [
            {"bandwidth": 900000.7, "width": 640, "height": 360, "url": "u1.m3u8",
             "codecs": "avc1.64001f,mp4a.40.2"},
        ]
        result = build_master_playlist(entries)
        self.assertIn("BANDWIDTH=900000,", result)  # int() applied
        self.assertIn("RESOLUTION=640x360", result)

    def test_default_codecs_when_missing(self):
        entries = [{"bandwidth": 1, "width": 2, "height": 3, "url": "u.m3u8"}]
        result = build_master_playlist(entries)
        self.assertIn('CODECS="avc1.64001f,mp4a.40.2"', result)


class StreamSelectionTests(SimpleTestCase):
    def setUp(self):
        self.pipeline = MediaPipeline(helper=SimpleNamespace())

    def test_video_selection_ignores_attached_cover(self):
        streams = [
            {
                "index": 0,
                "codec_type": "video",
                "disposition": {"attached_pic": 1},
            },
            {"index": 2, "codec_type": "video", "disposition": {}},
        ]

        self.assertEqual(self.pipeline.select_best_video_stream(streams), "0:2")

    def test_audio_selection_prefers_english_over_first_stream(self):
        streams = [
            {"index": 1, "codec_type": "audio", "tags": {"language": "jpn"}},
            {"index": 3, "codec_type": "audio", "tags": {"language": "eng"}},
        ]

        self.assertEqual(self.pipeline.select_best_audio_stream(streams), "0:3")

    def test_audio_selection_falls_back_to_default_stream(self):
        streams = [
            {"index": 1, "codec_type": "audio", "disposition": {"default": 0}},
            {"index": 4, "codec_type": "audio", "disposition": {"default": 1}},
        ]

        self.assertEqual(self.pipeline.select_best_audio_stream(streams), "0:4")

    def test_audio_selection_returns_none_when_source_is_silent(self):
        streams = [{"index": 0, "codec_type": "video"}]

        self.assertIsNone(self.pipeline.select_best_audio_stream(streams))


class MediaNormalizationTests(SimpleTestCase):
    def setUp(self):
        self.pipeline = MediaPipeline(helper=SimpleNamespace())

    @patch("core.management.commands.media_pipeline.subprocess.run")
    def test_m4v_audio_is_normalized_instead_of_bypassed(self, run_mock):
        run_mock.return_value = SimpleNamespace(
            returncode=0,
            stdout="",
            stderr="",
        )
        streams = [
            {"index": 0, "codec_type": "video", "width": 1280, "height": 720, "disposition": {}},
            {"index": 1, "codec_type": "audio", "tags": {"language": "eng"}},
        ]

        with (
            patch.object(self.pipeline, "get_video_codec", return_value="h264"),
            patch.object(self.pipeline, "get_video_streams", return_value=streams),
            patch.object(self.pipeline, "probe_video_dimensions", return_value=(1280, 720)),
            tempfile.TemporaryDirectory() as output_dir,
        ):
            result = self.pipeline.convert_video(
                "/imports/movie.m4v",
                output_dir=output_dir,
            )

        command = run_mock.call_args.args[0]
        self.assertEqual(result, os.path.join(output_dir, "movie.mp4"))
        self.assertIn("copy", command)
        self.assertIn("aac", command)
        self.assertIn("0:1", command)

    def test_hls_validation_rejects_lost_source_audio(self):
        streams = [{"index": 0, "codec_type": "video"}]
        with patch.object(self.pipeline, "get_video_streams", return_value=streams):
            self.assertFalse(
                self.pipeline.validate_hls_rendition(
                    "/tmp/rendition.mp4",
                    expect_audio=True,
                )
            )

    @patch("core.management.commands.media_pipeline.subprocess.run")
    def test_hls_rendition_maps_selected_video_and_audio(self, run_mock):
        def run_ffmpeg(command, **_kwargs):
            segment_path = command[command.index("-hls_segment_filename") + 1]
            playlist_path = command[-1]
            open(segment_path, "wb").close()
            with open(playlist_path, "w", encoding="utf-8") as playlist:
                playlist.write("#EXTM3U\n#EXT-X-ENDLIST\n")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        run_mock.side_effect = run_ffmpeg
        with (
            patch.object(self.pipeline, "validate_hls_rendition", return_value=True),
            tempfile.TemporaryDirectory() as output_dir,
        ):
            result = self.pipeline.transcode_hls_rendition(
                "/imports/movie.mp4",
                720,
                output_dir,
                video_stream="0:2",
                audio_stream="0:5",
                expect_audio=True,
            )

        command = run_mock.call_args.args[0]
        self.assertIsNotNone(result)
        self.assertEqual(command.count("-map"), 2)
        self.assertIn("0:2", command)
        self.assertIn("0:5", command)
        self.assertIn("single_file+independent_segments", command)
