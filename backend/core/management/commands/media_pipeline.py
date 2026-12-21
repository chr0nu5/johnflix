"""
Unified Media Pipeline Command
Intelligently processes, converts, generates metadata, and imports media files.

This command combines all the functionality from johnflix-api commands:
- converter.py: Video conversion and codec handling
- name_extractor.py: Title, tags, and genre extraction from filenames
- metadata_exporter.py: Metadata extraction from file tags
- metadata_generator.py: TMDB API metadata enrichment
- importer.py: Database import and S3 upload

Usage:
    python manage.py media_pipeline --source /path/to/media
    python manage.py media_pipeline --source /path/to/media --interactive
    python manage.py media_pipeline --source /path/to/media --skip-metadata
"""

import glob
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import uuid
from fractions import Fraction
from pathlib import Path
from unittest.mock import MagicMock

import mutagen
import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, connections, transaction
from shared.helper import Helper
from shared.media import media_url as public_media_url

from core.ingest import stage_import
from core.ingest_storage import publish_video
from core.models import (
    AudioTrack,
    Content,
    Episode,
    Genre,
    Media,
    Movie,
    Photo,
    PhotoCollection,
    Season,
    Subtitle,
    Tag,
)

DEFAULT_HLS_RENDITIONS = "1080,720,480"
HLS_CODECS = "avc1.64001f,mp4a.40.2"
HLS_VIDEO_CODEC = "avc1.64001f"


def resolve_hls_renditions(raw=None):
    """
    Parse the HLS rendition ladder (list of heights) from a raw string,
    settings.HLS_RENDITIONS or the HLS_RENDITIONS env var ('1080,720,480').
    """
    if raw is None:
        raw = (
            getattr(settings, "HLS_RENDITIONS", None)
            or os.environ.get("HLS_RENDITIONS")
            or DEFAULT_HLS_RENDITIONS
        )
    heights = []
    for token in str(raw).replace(";", ",").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            height = int(token)
        except ValueError:
            continue
        if height > 0 and height not in heights:
            heights.append(height)
    return heights


def build_ladder(source_height, renditions):
    """
    Build the effective rendition ladder for a source video.

    Keeps only renditions whose height is <= the source height (never
    upscale). If none qualify (unknown or very small source), falls back to
    the source height (rounded to even) or the smallest preset when unknown.
    """
    heights = []
    for value in renditions or []:
        try:
            height = int(value)
        except (TypeError, ValueError):
            continue
        if height > 0 and height not in heights:
            heights.append(height)
    heights.sort(reverse=True)
    if not heights:
        return []

    try:
        source_height = int(source_height or 0)
    except (TypeError, ValueError):
        source_height = 0

    ladder = [h for h in heights if source_height and h <= source_height]
    if not ladder:
        ladder = [source_height - source_height % 2 if source_height >= 2 else min(heights)]
    return ladder


def rewrite_rendition_playlist(text, segment_url):
    """
    Rewrite a single-file fMP4 rendition playlist so every reference to the
    local segment file points at its final public URL.

    Replaces the URI attribute of #EXT-X-MAP (preserving its BYTERANGE) and
    every bare segment URI line. All other lines (#EXTINF, #EXT-X-BYTERANGE,
    headers) are preserved untouched.
    """
    out_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#EXT-X-MAP:"):
            out_lines.append(
                re.sub(r'URI="[^"]*"', f'URI="{segment_url}"', line)
            )
        elif not stripped or stripped.startswith("#"):
            out_lines.append(line)
        else:
            out_lines.append(segment_url)
    return "\n".join(out_lines) + "\n"


def rendition_rates(text, fallback):
    """Peak over contiguous 0.5–1.5 target-duration windows and average media rate."""
    target = re.search(r"#EXT-X-TARGETDURATION:([0-9]+)", text)
    times = [float(t) for t in re.findall(r"#EXTINF:([0-9]+(?:[.][0-9]+)?)", text)]
    bits = [int(n) * 8 for n in re.findall(r"#EXT-X-BYTERANGE:([0-9]+)", text)]
    if not target or not times or len(times) != len(bits) or min(times) <= 0:
        return fallback, fallback
    length = int(target[1])
    average = math.ceil(sum(bits) / sum(times))
    peak = 0
    for first in range(len(times)):
        seconds = size = 0
        for index in range(first, len(times)):
            seconds += times[index]
            if seconds > 1.5 * length:
                break
            size += bits[index]
            if seconds >= 0.5 * length:
                peak = max(peak, size / seconds)
    return math.ceil(peak) or average, average


def build_master_playlist(entries):
    """
    Build a master playlist from rendition entries.

    Each entry is a dict with: bandwidth (int, bits/s), width, height (int),
    codecs (str) and url (absolute playlist URL).
    """
    lines = ["#EXTM3U", "#EXT-X-VERSION:7"]
    for entry in entries:
        lines.append(
            "#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},{average}"
            'RESOLUTION={width}x{height},CODECS="{codecs}"'.format(
                bandwidth=int(entry["bandwidth"]),
                average=f"AVERAGE-BANDWIDTH={entry['average']}," if entry.get("average") else "",
                width=int(entry["width"]),
                height=int(entry["height"]),
                codecs=entry.get("codecs", HLS_CODECS),
            )
        )
        lines.append(entry["url"])
    return "\n".join(lines) + "\n"


class MediaPipeline:
    """Core media processing pipeline"""

    SUPPORTED_VIDEO_CODECS = ["mpeg4", "hevc", "h264", "av1"]
    SUPPORTED_VIDEO_EXTENSIONS = ["mp4", "m4v", "mkv", "avi", "mov", "webm"]
    SUPPORTED_SUBTITLE_EXTENSIONS = ["srt", "vtt"]
    SUPPORTED_AUDIO_EXTENSIONS = ["m4a", "mp3", "aac", "ogg", "opus", "wav", "flac"]
    SUPPORTED_IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp", "gif"]
    LANGUAGE_ALIASES = {
        "br": "pt-br",
        "ptbr": "pt-br",
        "pt-br": "pt-br",
        "por": "pt",
        "portuguese": "pt",
        "portugues": "pt",
        "pt": "pt",
        "en": "en",
        "eng": "en",
        "english": "en",
        "jp": "ja",
        "jpn": "ja",
        "ja": "ja",
        "japanese": "ja",
        "japones": "ja",
        "es": "es",
        "spa": "es",
        "spanish": "es",
    }
    LANGUAGE_LABELS = {
        "pt-br": "Português (Brasil)",
        "pt": "Português",
        "en": "English",
        "ja": "Japanese",
        "es": "Spanish",
        "und": "Original",
    }

    def __init__(self, helper, interactive=False, skip_metadata=False, tmdb_key=None, verify=False,
                 output_mode=None, hls_renditions=None):
        self.reprocess = False
        self.stage_dir = None
        self.archive_dir = None
        self.inbox = None
        self.item = None
        self.stable_only = False
        self.upload_failed = False
        self.helper = helper
        self.interactive = interactive
        self.skip_metadata = skip_metadata
        self.verify = verify
        # Only the explicit transcode_hls command builds ladders. Old stacks
        # may still export MEDIA_PIPELINE_OUTPUT=hls.
        self.output_mode = "mp4"
        self.hls_renditions = (
            list(hls_renditions) if hls_renditions else resolve_hls_renditions()
        )
        self.tmdb_key = tmdb_key or settings.TMDB_API_KEY
        self.tmdb_api_url = "https://api.themoviedb.org"
        self.tmdb_img_url = "https://image.tmdb.org"
        self.stats = {
            "processed": 0,
            "converted": 0,
            "metadata_generated": 0,
            "imported": 0,
            "failed": 0,
            "skipped": 0,
            "deleted": 0,
            "inputs_removed": 0,
            "episodes_imported": 0,
            "animes_imported": 0,
            "series_created": 0,
            "seasons_created": 0,
            "photos_imported": 0,
            "collections_created": 0,
            "audio_imported": 0,
        }

    def reconnect_db(self):
        """Drop connections before the next ORM call.

        Postgres idle_session_timeout is 15 minutes. A transcode often runs
        longer, the server closes the socket, and Django keeps using it.
        The next movie then fails with "the connection is closed" and the
        source file is left in place. Closing here opens a new connection
        on the following query without touching those files.
        """
        close_old_connections()
        for conn in connections.all():
            # A test or an open transaction still owns this connection.
            # Closing it would drop that transaction. Idle production
            # imports are not inside one when this runs.
            if getattr(conn, "in_atomic_block", False):
                continue
            conn.close()

    def normalize_language_code(self, value):
        if not value:
            return "und"

        code = value.strip().lower().replace("_", "-").replace(".", "-")
        code = re.sub(r"[^a-z-]+", "", code)
        if not code:
            return "und"

        compact = code.replace("-", "")
        return self.LANGUAGE_ALIASES.get(code) or self.LANGUAGE_ALIASES.get(compact) or code

    def language_label(self, language):
        language = self.normalize_language_code(language)
        return self.LANGUAGE_LABELS.get(language, language.upper())

    def _language_suffix_from_stem(self, stem):
        tokens = [token for token in re.split(r"[.\s_-]+", stem) if token]
        if not tokens:
            return None

        candidates = []
        if len(tokens) >= 2:
            candidates.append(f"{tokens[-2]}-{tokens[-1]}")
        candidates.append(tokens[-1])

        for candidate in candidates:
            normalized = self.normalize_language_code(candidate)
            if normalized != "und" and (
                candidate.strip().lower() in self.LANGUAGE_ALIASES
                or candidate.strip().lower().replace("-", "") in self.LANGUAGE_ALIASES
            ):
                return normalized

        return None

    def strip_sidecar_language_suffix(self, filename):
        stem, ext = os.path.splitext(os.path.basename(filename))
        language = self._language_suffix_from_stem(stem)
        if not language:
            return filename

        patterns = [
            r"([.\s_-]+pt[.\s_-]*br)$",
            r"([.\s_-]+pt-br)$",
            r"([.\s_-]+br)$",
            r"([.\s_-]+por)$",
            r"([.\s_-]+portuguese)$",
            r"([.\s_-]+portugues)$",
            r"([.\s_-]+pt)$",
            r"([.\s_-]+eng)$",
            r"([.\s_-]+english)$",
            r"([.\s_-]+en)$",
            r"([.\s_-]+jpn)$",
            r"([.\s_-]+japanese)$",
            r"([.\s_-]+japones)$",
            r"([.\s_-]+jp)$",
            r"([.\s_-]+ja)$",
            r"([.\s_-]+spa)$",
            r"([.\s_-]+spanish)$",
            r"([.\s_-]+es)$",
        ]
        stripped = stem
        for pattern in patterns:
            stripped = re.sub(pattern, "", stripped, flags=re.IGNORECASE)
        return f"{stripped}{ext}"

    def parse_sidecar_language(self, filepath):
        stem = os.path.splitext(os.path.basename(filepath))[0]
        language = self._language_suffix_from_stem(stem) or "und"
        return language, self.language_label(language)

    def _sidecar_matches_media_stem(self, media_stem, sidecar_stem):
        media_lower = media_stem.lower()
        sidecar_lower = sidecar_stem.lower()

        if sidecar_lower == media_lower:
            return True

        if sidecar_lower.startswith(media_lower):
            suffix = sidecar_lower[len(media_lower):]
            if not suffix or suffix[0] in ". _-":
                return True

        media_norm = re.sub(r"[^a-z0-9]+", "", media_lower)
        sidecar_norm = re.sub(r"[^a-z0-9]+", "", sidecar_lower)
        stripped_sidecar = self.strip_sidecar_language_suffix(sidecar_stem)
        stripped_norm = re.sub(
            r"[^a-z0-9]+", "", os.path.splitext(stripped_sidecar)[0].lower()
        )

        return media_norm and sidecar_norm and (
            sidecar_norm == media_norm or stripped_norm == media_norm
        )

    def find_sidecar_files(self, media_filepath, extensions):
        media_dir = os.path.dirname(media_filepath)
        if not os.path.isdir(media_dir):
            return []

        media_stem = os.path.splitext(os.path.basename(media_filepath))[0]
        matches = []
        for filename in os.listdir(media_dir):
            ext = os.path.splitext(filename)[1].lower().lstrip(".")
            if ext not in extensions:
                continue
            sidecar_stem = os.path.splitext(filename)[0]
            if self._sidecar_matches_media_stem(media_stem, sidecar_stem):
                matches.append(os.path.join(media_dir, filename))

        matches.sort(
            key=lambda path: (
                os.path.splitext(os.path.basename(path))[0].lower()
                != media_stem.lower(),
                os.path.basename(path).lower(),
            )
        )
        return matches

    def sidecar_matches_any_media(self, sidecar_path, media_paths):
        """Return True when a subtitle/audio sidecar belongs to a media file nearby."""
        sidecar_dir = os.path.dirname(sidecar_path)
        sidecar_stem = os.path.splitext(os.path.basename(sidecar_path))[0]

        for media_path in media_paths:
            if os.path.dirname(media_path) != sidecar_dir:
                continue
            media_stem = os.path.splitext(os.path.basename(media_path))[0]
            if self._sidecar_matches_media_stem(media_stem, sidecar_stem):
                return True

        return False

    def sanitize_filename(self, path):
        """Sanitize filenames removing special characters and normalizing spaces"""
        directory = os.path.dirname(path)
        filename = os.path.basename(path)

        # Remove special characters, keep only alphanumeric, dots, spaces, underscores
        new_filename = re.sub(r"[^0-9a-zA-Z_./\s]+", "", filename)
        new_filename = new_filename.replace(" ", "_")

        new_path = os.path.join(directory, new_filename)

        if new_path != path and os.path.exists(path):
            if self.verify:
                print(f"  [VERIFY] Would sanitize: {filename} → {new_filename}")
                return path  # Return original path so downstream can find it

            os.rename(path, new_path)
            print(f"✓ Sanitized: {filename} → {new_filename}")
            return new_path

        return path

    def extract_metadata_from_filename(self, filename):
        """
        Extract title, year, tags, and genres from filename patterns.

        Supports multiple patterns:
        1. Release format: "Movie.Title.2025.720p.WEBRip.x264.mp4"
        2. Manual curation: "Movie Title (Actor) {Genre}.mp4"
        3. Hybrid: "Movie.Title.2025 (Actor) {Genre}.mp4"

        Returns dict with title, year, tags, genres
        """
        name = os.path.splitext(filename)[0]
        year = None
        year_position = None

        # Common release markers that indicate end of title
        # These are quality/source/codec indicators
        release_markers = [
            r"\d{3,4}[pP]",  # 720p, 1080p, 2160p
            r"[Ww][Ee][Bb][Rr][Ii][Pp]",  # WEBRip, webrip
            r"[Ww][Ee][Bb]-?[Dd][Ll]",  # WEB-DL, WEBDL
            r"[Bb][Ll][Uu][Rr][Aa][Yy]",  # BluRay, Bluray
            r"[Bb][Dd][Rr][Ii][Pp]",  # BDRip
            r"[Dd][Vv][Dd][Rr][Ii][Pp]",  # DVDRip
            r"[Hh][Dd][Rr][Ii][Pp]",  # HDRip
            r"[Xx]\.?264",  # x264, X264, x.264
            r"[Xx]\.?265",  # x265, X265, x.265
            r"[Hh]\.?264",  # h264, H264, h.264
            r"[Hh]\.?265",  # h265, H265, h.265
            r"[Hh][Ee][Vv][Cc]",  # HEVC
            r"10[Bb][Ii][Tt]",  # 10bit
            r"[Aa][Aa][Cc]",  # AAC
            r"[Aa][Cc]3",  # AC3
            r"[Dd][Tt][Ss]",  # DTS
            r"[Yy][Tt][Ss]",  # YTS
            r"[Rr][Aa][Rr][Bb][Gg]",  # RARBG
            r"[Ee][Tt][Rr][Gg]",  # ETRG
        ]

        # Extract year (4 digits, typically 1900-2099)
        year_match = re.search(
            r"[\s._\-\(\[](?P<year>(?:19|20)\d{2})(?:$|[\s._\-\)\]])",
            name,
        )
        if year_match:
            year = int(year_match.group("year"))
            # Mark position where year was found so title parsing does not keep it.
            year_position = year_match.start()

        # Extract tags (parentheses) and genres (curly braces)
        raw_tags = [t.strip() for t in re.findall(r"\((.*?)\)", name) if t.strip()]
        tags = []
        for tag in raw_tags:
            # A parenthesized year is release metadata, not manual curation.
            if re.fullmatch(r"(?:19|20)\d{2}", tag):
                if year is None:
                    year = int(tag)
                    year_position = name.find(f"({tag})")
                continue
            tags.append(tag)

        genres = [g.strip() for g in re.findall(r"\{(.*?)\}", name) if g.strip()]

        # Start with full name for title extraction
        title = name

        # If we found a year, try to extract title intelligently
        if year and year_position is not None:
            # Split by year and take everything before it as title
            title = name[:year_position]
        else:
            # Try to find first release marker and use everything before it
            earliest_position = len(title)
            for marker_pattern in release_markers:
                match = re.search(marker_pattern, title, re.IGNORECASE)
                if match and match.start() < earliest_position:
                    earliest_position = match.start()

            if earliest_position < len(title):
                title = title[:earliest_position]

        # Remove tags and genres from title
        for t in raw_tags:
            title = title.replace(f"({t})", "")
        for g in genres:
            title = title.replace(f"{{{g}}}", "")

        # Clean up title: replace dots/underscores with spaces, normalize spaces
        title = title.replace(".", " ").replace("_", " ")
        title = re.sub(r"\s+", " ", title)
        title = title.strip()

        # Title case for better readability
        title = title.title()

        return {
            "title": title,
            "year": year,
            "tags": tags,
            "genres": [g.strip().title() for g in genres],
        }

    def detect_episode_pattern(self, filename):
        """
        Detect if filename contains episode pattern.
        Supports: S01E01, S01 E01, s01e01, 1x01, Season 1 Episode 01
        Returns True if episode pattern found.
        """
        patterns = [
            r"[Ss](\d+)\s*[Ee](\d+)",  # S01E01, S01 E01, s01e01
            r"(\d+)[xX](\d+)",  # 1x01, 1X01
            r"[Ss]eason\s*(\d+).*[Ee]pisode\s*(\d+)",  # Season 1 Episode 01
        ]

        for pattern in patterns:
            if re.search(pattern, filename):
                return True
        return False

    def parse_episode_info(self, filename):
        """
        Parse episode information from filename.
        Returns dict with series_name, season, episode, or None if not an episode.

        Examples:
        - "Chuck S01E01.mp4" -> {series_name: "Chuck", season: 1, episode: 1}
        - "Chuck S01 E01.mp4" -> {series_name: "Chuck", season: 1, episode: 1}
        - "Game of Thrones 3x05.mkv" -> {series_name: "Game of Thrones", season: 3, episode: 5}
        """
        name = os.path.splitext(filename)[0]

        # Try different patterns
        patterns = [
            (r"(.+?)[Ss](\d+)\s*[Ee](\d+)", "sXeY"),  # S01E01, S01 E01
            (r"(.+?)(\d+)[xX](\d+)", "XxY"),  # 1x01
            (r"(.+?)[Ss]eason\s*(\d+).*[Ee]pisode\s*(\d+)", "season_episode"),
        ]

        for pattern, pattern_type in patterns:
            match = re.search(pattern, name)
            if match:
                series_name = match.group(1).strip()
                season_num = int(match.group(2))
                episode_num = int(match.group(3))

                # Clean up series name
                series_name = series_name.replace("_", " ").replace(".", " ")
                # Remove trailing hyphens (common in "Series Name - S01E01")
                series_name = re.sub(r"[-]+$", "", series_name)
                series_name = re.sub(r"\s+", " ", series_name).strip()
                series_name = series_name.title()

                return {
                    "series_name": series_name,
                    "season": season_num,
                    "episode": episode_num,
                    "original_filename": filename,
                }

        return None

    def detect_anime_pattern(self, filename):
        """
        Detect if filename is an anime episode.
        Anime patterns: [Group] Title - 01, Title 01, Title - Episode 01
        Returns True if anime pattern detected.
        """
        name = os.path.splitext(filename)[0]

        # Common anime fansub group indicators (in brackets)
        has_fansub_group = re.search(r"^\[.+?\]", name)

        # Anime episode patterns (usually just episode number without season)
        anime_patterns = [
            r"[-_\s]+(\d{1,3})[-_\s]+",  # "Title - 01 -" or "Title_01_"
            r"[-_\s]+(\d{1,3})[-_\s]*$",  # "Title - 01" or "Title 01" at end
            r"[-_\s]+[Ee]pisode[-_\s]*(\d{1,3})",  # "Title - Episode 01"
            r"[-_\s]+[Ee]p\.?[-_\s]*(\d{1,3})",  # "Title - Ep 01"
        ]

        has_episode_pattern = any(
            re.search(pattern, name) for pattern in anime_patterns
        )

        # Quality/codec patterns common in anime releases
        anime_quality_markers = [
            r"\d{3,4}[pP]",  # 720p, 1080p
            r"\[[\dA-F]{8}\]",  # CRC hash like [EAA1BBDC]
            r"[Bb][Dd]",  # BD (Blu-ray Disc)
        ]

        has_anime_markers = any(
            re.search(marker, name) for marker in anime_quality_markers
        )

        # If has fansub group OR (episode pattern AND no standard series pattern)
        if has_fansub_group:
            return True

        if has_episode_pattern and not self.detect_episode_pattern(filename):
            return True

        return False

    def parse_anime_info(self, filename):
        """
        Parse anime episode information from filename.
        Returns dict with anime_name, season (defaults to 1), episode, or None.

        Supports patterns:
        - [CBM] Neon Genesis Evangelion - 01 [720p][EAA1BBDC].mkv
        - Neon Genesis Evangelion 01.mkv
        - Neon Genesis Evangelion - Episode 01.mkv
        - Neon Genesis Evangelion s0101.mkv (season 01, episode 01)
        """
        name = os.path.splitext(filename)[0]

        # Remove fansub group if present (including trailing underscore/dash)
        name = re.sub(r"^\[.+?\][-_\s]*", "", name).strip()

        # Remove quality/codec markers
        name = re.sub(r"[-_\s]*\[[\dA-F]{8}\]", "", name)  # CRC hash
        name = re.sub(r"[-_\s]*\[?\d{3,4}[pP]\]?", "", name)  # Resolution
        name = re.sub(r"[-_\s]*\[?\d+[Bb][Ii][Tt]\]?", "", name)  # 10bit

        # Try to parse season+episode pattern like s0101
        season_episode_match = re.search(r"[Ss](\d{2})(\d{2})", name)
        if season_episode_match:
            season_num = int(season_episode_match.group(1))
            episode_num = int(season_episode_match.group(2))
            anime_name = name[: season_episode_match.start()].strip()
        else:
            standard_match = re.search(r"[Ss](\d+)\s*[Ee](\d+)", name)
            compact_match = re.search(r"(\d+)[xX](\d+)", name)

            if standard_match:
                season_num = int(standard_match.group(1))
                episode_num = int(standard_match.group(2))
                anime_name = name[: standard_match.start()].strip()
            elif compact_match:
                season_num = int(compact_match.group(1))
                episode_num = int(compact_match.group(2))
                anime_name = name[: compact_match.start()].strip()
            else:
                # Default season to 1 for anime
                season_num = 1

                # Try different episode patterns
                episode_patterns = [
                    r"[-_\s]+(\d{1,3})[-_\s]+",  # "Title - 01 -" or "Title_01_" (middle)
                    r"[-_\s]+(\d{1,3})[-_\s]*$",  # "Title - 01" (end)
                    r"[-_\s]+[Ee]pisode[-_\s]*(\d{1,3})",  # "Title - Episode 01"
                    r"[-_\s]+[Ee]p\.?[-_\s]*(\d{1,3})",  # "Title - Ep 01"
                ]

                episode_num = None
                for pattern in episode_patterns:
                    match = re.search(pattern, name)
                    if match:
                        episode_num = int(match.group(1))
                        anime_name = name[: match.start()].strip()
                        break

                if not episode_num:
                    return None

        # Clean up anime name
        anime_name = anime_name.replace("_", " ").replace(".", " ")
        anime_name = re.sub(r"\s+", " ", anime_name).strip()

        # Remove trailing dash/underscore
        anime_name = re.sub(r"[-_\s]+$", "", anime_name)

        return {
            "anime_name": anime_name,
            "season": season_num,
            "episode": episode_num,
            "original_filename": filename,
            "is_anime": True,
        }

    def extract_metadata_from_file_tags(self, filepath):
        """Extract metadata from file's embedded tags (MP4, M4V, etc.)"""
        try:
            data = mutagen.File(filepath)
            if not data:
                return {}

            metadata = {}

            # Extract common metadata fields
            if "©nam" in data and len(data["©nam"]) > 0:
                metadata["title"] = data["©nam"][0]

            if "©day" in data and len(data["©day"]) > 0:
                metadata["date"] = data["©day"][0]

            if "©gen" in data and len(data["©gen"]) > 0:
                metadata["genres"] = [
                    g.strip().title() for g in data["©gen"][0].split(",")
                ]

            if "©des" in data or "desc" in data:
                desc = data.get("©des", data.get("desc", []))
                if desc and len(desc) > 0:
                    metadata["description"] = desc[0]

            # Extract cover art if present
            if "covr" in data and len(data["covr"]) > 0:
                if self.verify:
                    metadata["cover_path"] = "/app/tmp/dummy_cover_from_tags.png"
                    print("  [VERIFY] Found embedded cover art")
                else:
                    cover = data["covr"][0]
                    cover_filename = f"{uuid.uuid4()}.png"
                    cover_path = os.path.join(os.path.dirname(filepath), cover_filename)
                    with open(cover_path, "wb") as image:
                        image.write(cover)
                    metadata["cover_path"] = cover_path

            return metadata

        except Exception as e:
            print(f"  ⚠ Could not extract metadata from file tags: {e}")
            return {}

    def get_video_codec(self, filepath):
        """Get video codec using ffprobe"""
        try:
            process = subprocess.run(
                [
                    "ffprobe",
                    "-v", "error",
                    "-select_streams", "V:0",
                    "-show_entries", "stream=codec_name",
                    "-of", "default=noprint_wrappers=1:nokey=1",
                    filepath,
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            return process.stdout.strip() if process.returncode == 0 else None
        except Exception as e:
            print(f"  ⚠ Could not detect codec: {e}")
            return None

    def get_video_streams(self, filepath):
        """Return ffprobe stream metadata without parsing human-readable output."""
        try:
            process = subprocess.run(
                [
                    "ffprobe",
                    "-v", "error",
                    "-show_streams",
                    "-of", "json",
                    filepath,
                ],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if process.returncode != 0:
                return []
            return json.loads(process.stdout or "{}").get("streams", [])
        except Exception as e:
            print(f"  ⚠ Could not analyze video streams: {e}")
            return []

    def select_best_video_stream(self, streams):
        """Select the first real video stream, ignoring attached cover art."""
        for stream in streams:
            if stream.get("codec_type") != "video":
                continue
            disposition = stream.get("disposition") or {}
            if disposition.get("attached_pic") in (1, "1", True):
                continue
            return f"0:{stream.get('index')}"
        return None

    def select_best_audio_stream(self, streams):
        """Prefer English, then Portuguese, then the default/first audio."""
        audio_streams = [
            stream for stream in streams if stream.get("codec_type") == "audio"
        ]
        if not audio_streams:
            return None

        def language(stream):
            tags = stream.get("tags") or {}
            return str(
                tags.get("language") or stream.get("TAG:language") or ""
            ).lower()

        for preferred in (("eng", "en"), ("por", "pt", "pt-br")):
            match = next(
                (stream for stream in audio_streams if language(stream) in preferred),
                None,
            )
            if match:
                return f"0:{match.get('index')}"

        default_stream = next(
            (
                stream
                for stream in audio_streams
                if (stream.get("disposition") or {}).get("default")
                in (1, "1", True)
            ),
            audio_streams[0],
        )
        return f"0:{default_stream.get('index')}"

    def has_audio_stream(self, filepath):
        return self.select_best_audio_stream(
            self.get_video_streams(filepath)
        ) is not None

    def convert_video(self, filepath, output_dir="/app/tmp"):
        """
        Convert video to MP4 with proper codec and audio stream selection.
        If codec is not supported, re-encodes to H.264.
        Returns: path to converted file or None
        """
        # Check verify mode first
        if self.verify:
            print("  [VERIFY] Would convert/check video format")
            # Return original filepath to allow pipeline to continue with metadata extraction
            return filepath

        codec = self.get_video_codec(filepath)

        if not codec:
            print("  ⚠ Could not detect codec, attempting conversion anyway...")
            codec = "unknown"

        # Check if codec is supported for direct copy
        use_copy = codec in self.SUPPORTED_VIDEO_CODECS

        if not use_copy:
            print(
                f"  ⚠ Codec '{codec}' not supported for direct copy, will re-encode to H.264"
            )

        streams = self.get_video_streams(filepath)
        video_stream = self.select_best_video_stream(streams)
        audio_stream = self.select_best_audio_stream(streams)
        if not video_stream:
            print("  ✗ No playable video stream found")
            return None

        filename = os.path.basename(filepath)
        name = os.path.splitext(filename)[0]
        output = os.path.join(output_dir, f"{name}.mp4")

        selected = next(stream for stream in streams if f"0:{stream.get('index')}" == video_stream)
        dimensions = (selected.get("width"), selected.get("height"))
        ffmpeg_cmd = ["ffmpeg", "-y", "-xerror", "-noautorotate", "-i", filepath, "-map", video_stream]
        if audio_stream:
            ffmpeg_cmd.extend(["-map", audio_stream])
        else:
            ffmpeg_cmd.append("-an")

        # Copy compatible video, but always normalize audio for browser safety.
        if use_copy:
            print(
                f"  → Converting with video:{video_stream}, audio:{audio_stream or 'none'} "
                "(video copy + AAC audio)"
            )
            ffmpeg_cmd.extend(["-c:v", "copy"])
        else:
            print(
                f"  → Re-encoding with video:{video_stream}, "
                f"audio:{audio_stream or 'none'} (H.264 + AAC)"
            )
            print("  ⏳ This may take several minutes depending on file size...")
            ffmpeg_cmd.extend(
                ["-c:v", "libx264", "-preset", "medium", "-crf", "23"]
            )

        if audio_stream:
            ffmpeg_cmd.extend(
                ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
            )
        ffmpeg_cmd.extend(["-sn", "-dn", "-movflags", "+faststart", output])

        try:
            process = subprocess.run(
                ffmpeg_cmd,
                capture_output=True,
                text=True,
            )

            if process.returncode == 0:
                if not all(dimensions) or self.probe_video_dimensions(output) != dimensions:
                    print("  ✗ Cannot confirm original video dimensions")
                    return None
                if use_copy:
                    print("  ✓ Converted successfully")
                else:
                    print("  ✓ Re-encoded successfully")
                self.stats["converted"] += 1
                return output
            else:
                stderr = process.stderr or ""
                print(f"  ✗ Conversion failed with return code {process.returncode}")
                if stderr:
                    print(f"  ✗ FFmpeg error: {stderr[-500:]}")  # Last 500 chars
                return None

        except Exception as e:
            print(f"  ✗ Conversion error: {e}")
            return None

    def probe_video_dimensions(self, filepath):
        """Return (width, height) of the first video stream via ffprobe."""
        cmd = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=s=x:p=0",
            filepath,
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            output = (result.stdout or "").strip().splitlines()
            if result.returncode == 0 and output:
                parts = output[0].split("x")
                if len(parts) >= 2:
                    return int(parts[0]), int(parts[1])
        except Exception as e:
            print(f"  ⚠ Could not probe video dimensions: {e}")
        return 0, 0

    def probe_media_duration(self, filepath):
        """Return media duration in seconds via ffprobe (0.0 on failure)."""
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            filepath,
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if result.returncode == 0 and result.stdout.strip():
                return float(result.stdout.strip())
        except Exception as e:
            print(f"  ⚠ Could not probe duration: {e}")
        return 0.0

    def validate_hls_rendition(self, segment_path, expect_audio):
        """Decode the generated fMP4 before it is uploaded and persisted."""
        streams = self.get_video_streams(segment_path)
        stream_types = {stream.get("codec_type") for stream in streams}
        if "video" not in stream_types:
            print("  ✗ HLS validation failed: rendition has no video stream")
            return False
        if expect_audio and "audio" not in stream_types:
            print("  ✗ HLS validation failed: source audio was lost")
            return False

        cmd = [
            "ffmpeg", "-v", "error", "-i", segment_path,
            "-map", "0:v:0", "-t", "1",
        ]
        if expect_audio:
            cmd.extend(["-map", "0:a:0"])
        cmd.extend(["-f", "null", "-"])
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=90
            )
        except Exception as exc:
            print(f"  ✗ HLS validation error: {exc}")
            return False
        if result.returncode != 0:
            print(f"  ✗ HLS decode validation failed: {(result.stderr or '')[-500:]}")
            return False
        return True

    def transcode_hls_rendition(
        self,
        src_path,
        height,
        out_dir,
        stem=None,
        expect_audio=None,
        video_stream=None,
        audio_stream=None,
    ):
        """
        Transcode one HLS rendition: single-file fMP4 segment + playlist.

        The segment uses a .mp4 extension (a fragmented MP4 is a valid MP4
        file) so the upload whitelist accepts it and it is served with the
        video/mp4 content type for byte-range requests.

        Returns (playlist_path, segment_path) or None on failure.
        """
        stem = stem or os.path.splitext(os.path.basename(src_path))[0]
        playlist_path = os.path.join(out_dir, f"{stem}_{height}p.m3u8")
        segment_path = os.path.join(out_dir, f"{stem}_{height}p.mp4")

        if video_stream is None:
            streams = self.get_video_streams(src_path)
            video_stream = self.select_best_video_stream(streams)
            audio_stream = self.select_best_audio_stream(streams)
        if not video_stream:
            print(f"  ✗ No playable video stream found for {height}p rendition")
            return None
        if expect_audio is None:
            expect_audio = audio_stream is not None
        if expect_audio and not audio_stream:
            print(f"  ✗ Expected source audio is unavailable for {height}p rendition")
            return None

        cmd = [
            "ffmpeg",
            "-y",
            "-i", src_path,
            "-map", video_stream,
            "-vf", f"scale=-2:{height}",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "23",
            "-force_key_frames", "expr:gte(t,n_forced*6)",
        ]
        if audio_stream:
            cmd.extend(
                [
                    "-map", audio_stream,
                    "-c:a", "aac",
                    "-b:a", "192k",
                    "-ar", "48000",
                    "-ac", "2",
                ]
            )
        else:
            cmd.append("-an")
        cmd.extend([
            "-sn", "-dn",
            "-movflags", "+faststart",
            "-f", "hls",
            "-hls_time", "6",
            "-hls_playlist_type", "vod",
            "-hls_segment_type", "fmp4",
            "-hls_flags", "single_file+independent_segments",
            "-hls_segment_filename", segment_path,
            playlist_path,
        ])
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
        except Exception as e:
            print(f"  ✗ HLS transcode error ({height}p): {e}")
            return None

        if (
            result.returncode != 0
            or not os.path.exists(playlist_path)
            or not os.path.exists(segment_path)
        ):
            print(f"  ✗ ffmpeg failed for {height}p rendition (code {result.returncode})")
            stderr = (result.stderr or "").strip()
            if stderr:
                print(f"  ✗ FFmpeg error: {stderr[-500:]}")
            for path in (playlist_path, segment_path):
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass
            return None

        if not self.validate_hls_rendition(
            segment_path, expect_audio=audio_stream is not None
        ):
            for path in (playlist_path, segment_path):
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass
            return None

        return playlist_path, segment_path

    def transcode_and_upload_hls(self, src_path, working_dir):
        """
        Transcode a video into a multi-quality HLS ladder and upload it.

        For each rendition: transcode to a single-file fMP4 segment +
        playlist, upload the segment, rewrite the playlist so it points at
        the segment's public URL, upload the playlist. Then build and upload
        a master playlist referencing every rendition playlist.

        Returns the storage name of the master playlist (goes into the same
        Movie.media/Episode.media field) or None on failure.
        """
        stem = os.path.splitext(os.path.basename(src_path))[0]

        if self.verify:
            print("  [VERIFY] Would transcode to HLS ladder and upload master playlist")
            return f"s3://verify-bucket/{stem}_master.m3u8"

        _, source_height = self.probe_video_dimensions(src_path)
        ladder = build_ladder(source_height, self.hls_renditions)
        if not ladder:
            print("  ✗ No HLS renditions configured (HLS_RENDITIONS is empty)")
            return None

        duration = self.probe_media_duration(src_path)
        source_streams = self.get_video_streams(src_path)
        source_video_stream = self.select_best_video_stream(source_streams)
        source_audio_stream = self.select_best_audio_stream(source_streams)
        if not source_video_stream:
            print("  ✗ Source has no playable video stream")
            return None
        source_has_audio = source_audio_stream is not None
        if not source_has_audio:
            print("  ⚠ Source has no audio stream; producing video-only HLS")
        print(
            f"  🎞️  HLS ladder for {source_height or '?'}p source: "
            + ", ".join(f"{h}p" for h in ladder)
        )

        temp_files = []
        entries = []
        try:
            for height in ladder:
                rendition = self.transcode_hls_rendition(
                    src_path,
                    height,
                    working_dir,
                    stem,
                    expect_audio=source_has_audio,
                    video_stream=source_video_stream,
                    audio_stream=source_audio_stream,
                )
                if not rendition:
                    return None
                playlist_path, segment_path = rendition
                temp_files.extend([playlist_path, segment_path])

                out_width, out_height = self.probe_video_dimensions(segment_path)
                segment_size = os.path.getsize(segment_path)
                if duration > 0:
                    bandwidth = int(segment_size * 8 / duration)
                else:
                    bandwidth = segment_size * 8

                with open(playlist_path, "r", encoding="utf-8") as fh:
                    playlist_text = fh.read()

                bandwidth, average = rendition_rates(playlist_text, bandwidth)
                segment_name = self.upload_to_s3(segment_path, delete=True)
                if not segment_name:
                    print(f"  ✗ Failed to upload HLS segment ({height}p)")
                    return None

                rewritten = rewrite_rendition_playlist(
                    playlist_text, public_media_url(segment_name)
                )
                with open(playlist_path, "w", encoding="utf-8") as fh:
                    fh.write(rewritten)

                playlist_name = self.upload_to_s3(playlist_path, delete=True)
                if not playlist_name:
                    print(f"  ✗ Failed to upload HLS playlist ({height}p)")
                    return None

                entries.append(
                    {
                        "bandwidth": bandwidth, "average": average,
                        "width": out_width or 0,
                        "height": out_height or height,
                        "codecs": (
                            HLS_CODECS if source_has_audio else HLS_VIDEO_CODEC
                        ),
                        "url": public_media_url(playlist_name),
                    }
                )
                print(
                    f"  ✓ HLS rendition ready: {height}p "
                    f"({out_width}x{out_height}, ~{bandwidth // 1000} kbps)"
                )

            master_path = os.path.join(working_dir, f"{stem}_master.m3u8")
            temp_files.append(master_path)
            with open(master_path, "w", encoding="utf-8") as fh:
                fh.write(build_master_playlist(entries))

            master_name = self.upload_to_s3(master_path, delete=True)
            if not master_name:
                print("  ✗ Failed to upload HLS master playlist")
                return None

            print(f"  ✓ HLS master playlist uploaded: {master_name}")
            return master_name
        finally:
            for path in temp_files:
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass

    def find_subtitle_file(self, video_filepath):
        """Find subtitle file matching video filename (tolerant to sanitize renames)."""
        subtitle_files = self.find_sidecar_files(
            video_filepath, self.SUPPORTED_SUBTITLE_EXTENSIONS
        )
        if subtitle_files:
            subtitle_path = subtitle_files[0]
            print(f"  ✓ Found subtitle: {os.path.basename(subtitle_path)}")
            return subtitle_path

        return None

    def find_audio_files(self, media_filepath):
        audio_files = self.find_sidecar_files(
            media_filepath, self.SUPPORTED_AUDIO_EXTENSIONS
        )
        if audio_files:
            print(f"  ✓ Found {len(audio_files)} audio sidecar(s)")
            for audio_file in audio_files:
                language, label = self.parse_sidecar_language(audio_file)
                print(f"    • {os.path.basename(audio_file)} ({label}/{language})")
        return audio_files

    def upload_audio_sidecars(self, media_filepath, original_filepath=None, existing=None):
        candidates = []
        candidates.extend(self.find_audio_files(media_filepath))
        if original_filepath and original_filepath != media_filepath:
            candidates.extend(self.find_audio_files(original_filepath))

        unique_candidates = []
        seen = set()
        for path in candidates:
            if path in seen:
                continue
            seen.add(path)
            unique_candidates.append(path)

        audio_tracks = []
        for path in unique_candidates:
            language, label = self.parse_sidecar_language(path)
            if existing and existing.audio_tracks.filter(language=language, label=label).exists():
                continue
            if self.verify:
                print(
                    f"  [VERIFY] Would upload audio sidecar: "
                    f"{os.path.basename(path)} ({label})"
                )
                audio_tracks.append(
                    {"language": language, "label": label, "audio_url": path}
                )
                continue

            audio_url = self.upload_to_s3(path, delete=True)
            if not audio_url:
                print(f"  ⚠ Failed to upload audio sidecar: {os.path.basename(path)}")
                self.stats["failed"] += 1
                continue

            audio_tracks.append(
                {"language": language, "label": label, "audio_url": audio_url}
            )

        return audio_tracks

    def attach_audio_tracks(self, media_obj, audio_tracks):
        if not audio_tracks:
            return []

        attached = []
        for audio_data in audio_tracks:
            language = audio_data.get("language") or "und"
            label = audio_data.get("label") or self.language_label(language)
            audio_url = audio_data.get("audio_url")
            if not audio_url:
                continue

            if media_obj.audio_tracks.filter(language=language, label=label).exists():
                print(
                    f"  ℹ️  Audio track already exists for {media_obj.title}: "
                    f"{label} ({language})"
                )
                continue

            track = AudioTrack.objects.create(
                language=language,
                label=label,
                audio=audio_url,
            )
            media_obj.audio_tracks.add(track)
            attached.append(track)
            self.stats["audio_imported"] = self.stats.get("audio_imported", 0) + 1
            print(f"  ✓ Attached audio: {label} ({language})")

        return attached

    def extract_embedded_subtitles(self, video_filepath, output_dir="/app/tmp"):
        """Extract embedded subtitles from video file using ffmpeg"""
        if self.verify:
            print("  [VERIFY] Would check for and extract embedded subtitles")
            return None

        try:
            # First, check if video has embedded subtitles
            probe_cmd = [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "s",
                "-show_entries",
                "stream=index:stream_tags=language",
                "-of",
                "json",
                video_filepath,
            ]

            result = subprocess.run(
                probe_cmd, capture_output=True, text=True, timeout=30
            )

            if result.returncode != 0 or not result.stdout.strip():
                return None

            import json

            probe_data = json.loads(result.stdout)

            if not probe_data.get("streams"):
                return None

            # Get first subtitle stream
            subtitle_stream = probe_data["streams"][0]
            stream_index = subtitle_stream.get("index", 0)
            language = subtitle_stream.get("tags", {}).get("language", "und")

            print(
                f"  📝 Found embedded subtitle (stream {stream_index}, language: {language})"
            )

            # Extract subtitle to SRT format
            base_name = os.path.splitext(os.path.basename(video_filepath))[0]
            srt_output = os.path.join(output_dir, f"{base_name}_embedded.srt")
            vtt_output = os.path.join(output_dir, f"{base_name}_embedded.vtt")

            extract_cmd = [
                "ffmpeg",
                "-y",
                "-i",
                video_filepath,
                "-map",
                f"0:{stream_index}",
                "-c:s",
                "srt",
                srt_output,
            ]

            result = subprocess.run(
                extract_cmd, capture_output=True, text=True, timeout=60
            )

            if result.returncode != 0 or not os.path.exists(srt_output):
                print("  ⚠ Failed to extract embedded subtitle")
                return None

            print("  ✓ Extracted embedded subtitle to SRT")

            # Convert SRT to VTT
            vtt_path = self.convert_subtitle(srt_output, output_dir)

            # Clean up temporary SRT file
            if vtt_path and os.path.exists(srt_output):
                try:
                    os.remove(srt_output)
                except OSError:
                    pass

            return vtt_path

        except subprocess.TimeoutExpired:
            print("  ⚠ Subtitle extraction timed out")
            return None
        except Exception as e:
            print(f"  ⚠ Error extracting embedded subtitles: {e}")
            return None

    def convert_subtitle(self, filepath, output_dir="/app/tmp"):
        """Convert SRT to VTT format"""
        if self.verify:
            target = os.path.splitext(os.path.basename(filepath))[0] + ".vtt"
            print(f"  [VERIFY] Would convert subtitle to VTT: {os.path.basename(filepath)} → {target}")
            return os.path.join(output_dir, target)

        if not filepath.endswith(".srt"):
            return filepath

        try:
            name = os.path.splitext(os.path.basename(filepath))[0]
            output = os.path.join(output_dir, f"{name}.vtt")

            with open(filepath, "r", encoding="utf-8", errors="ignore") as source:
                lines = source.readlines()

            with open(output, "w", encoding="utf-8") as dest:
                dest.write("WEBVTT\n\n")

                for line in lines:
                    line = line.strip()
                    # Remove HTML tags
                    line = re.sub("<[^<]+?>", "", line)
                    # Replace comma with dot in timestamps
                    line = line.replace(",", ".")
                    dest.write(f"{line}\n")

            print(
                f"  ✓ Converted subtitle: {os.path.basename(filepath)} → {os.path.basename(output)}"
            )
            if self.item:
                self.item.converted[Path(output)] = Path(filepath)
            return output

        except Exception as e:
            print(f"  ⚠ Subtitle conversion failed: {e}")
            return None

    def extract_video_info(self, filepath):
        """Read structured metadata. Invalid streams must remain eligible for retry."""
        result = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "V:0",
                "-show_entries", "format=duration:stream=width,height,avg_frame_rate,r_frame_rate,duration",
                "-of", "json", filepath,
            ],
            check=True, capture_output=True, text=True, timeout=60,
        )
        data = json.loads(result.stdout)
        streams = data.get("streams") or []
        if not streams:
            raise ValueError("No video stream in converted file")
        stream = streams[0]
        for raw in ((data.get("format") or {}).get("duration"), stream.get("duration")):
            try:
                duration = float(raw)
            except (ValueError, TypeError):
                continue
            if math.isfinite(duration) and duration > 0:
                break
        else:
            raise ValueError("No valid video duration")
        for key in ("avg_frame_rate", "r_frame_rate"):
            try:
                fps = float(Fraction(stream.get(key) or "0"))
            except (ValueError, TypeError, ZeroDivisionError, OverflowError):
                continue
            if math.isfinite(fps) and fps > 0:
                break
        else:
            raise ValueError("No valid frame rate")
        width, height = int(stream["width"]), int(stream["height"])
        if min(width, height) <= 0:
            raise ValueError("No valid video dimensions")
        return {"duration": duration, "frames": fps, "width": width, "height": height}

    def extract_cover_from_video(self, filepath, timestamp=None):
        if self.verify:
            return "/app/tmp/dummy_cover_from_video.png"

        # Keep the frame in the staged directory. FFmpeg ignores chapter/data tracks.
        cover_path = os.path.join(os.path.dirname(filepath), f"{uuid.uuid4()}.png")
        try:
            if timestamp is None:
                timestamp = self.probe_media_duration(filepath) * 0.75
            subprocess.run(
                [
                    "ffmpeg", "-nostdin", "-v", "error", "-ss", str(max(0, timestamp)),
                    "-i", filepath, "-map", "0:V:0", "-frames:v", "1", "-update", "1", cover_path,
                ],
                check=True, capture_output=True, timeout=60,
            )
            if os.path.isfile(cover_path) and os.path.getsize(cover_path) > 0:
                return cover_path
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"  ⚠ Could not extract cover: {exc}")
        return None

    def query_tmdb_movie(self, title, year=None):
        """Query TMDB API for movie metadata"""
        if not self.tmdb_key:
            return []

        try:
            params = {
                "query": title,
                "language": "en-US",
                "api_key": self.tmdb_key,
            }

            if year:
                params["year"] = year

            response = requests.get(
                f"{self.tmdb_api_url}/3/search/movie", params=params, timeout=10
            )

            data = response.json()

            if "results" in data and len(data["results"]) > 0:
                return data["results"]

            return []

        except Exception as e:
            print(f"  ⚠ TMDB query failed: {e}")
            return []

    def download_tmdb_image(self, path, size="w780"):
        """Download image from TMDB"""
        if self.verify:
            print(f"  [VERIFY] Would download image from TMDB: {path}")
            return "/app/tmp/dummy_tmdb_image.jpg"

        try:
            url = f"{self.tmdb_img_url}/t/p/{size}{path}"
            response = requests.get(url, stream=True, timeout=10)

            if response.status_code == 200:
                filename = f"{uuid.uuid4()}{os.path.splitext(path)[1]}"
                filepath = os.path.join(self.item.inbox.parent if self.item else "/app/tmp", filename)

                with open(filepath, "wb") as out_file:
                    for chunk in response.iter_content(chunk_size=8192):
                        out_file.write(chunk)

                return filepath

        except Exception as e:
            print(f"  ⚠ Failed to download image: {e}")
            return None

    def get_tmdb_cast(self, movie_id):
        """Get cast information from TMDB"""
        if not self.tmdb_key:
            return []

        try:
            response = requests.get(
                f"{self.tmdb_api_url}/3/movie/{movie_id}/credits",
                params={
                    "language": "en-US",
                    "api_key": self.tmdb_key,
                },
                timeout=10,
            )

            data = response.json()

            if "cast" in data and len(data["cast"]) > 0:
                # Return top 5 cast members
                return data["cast"][:5]

            return []

        except Exception as e:
            print(f"  ⚠ Failed to get cast: {e}")
            return []

    def enrich_with_tmdb(self, metadata):
        """Enrich metadata with TMDB data"""
        if self.skip_metadata:
            return metadata

        if not self.tmdb_key:
            print("  ℹ TMDB API key not configured, skipping enrichment")
            return metadata

        title = metadata.get("title")
        date = metadata.get("date")

        if not title:
            return metadata

        # Extract year - prefer from filename, then from date field
        year = metadata.get("year")
        if not year and date:
            try:
                if isinstance(date, str) and len(date) >= 4:
                    year = int(date[:4])
            except (ValueError, TypeError):
                pass

        if year:
            print(f"  🔍 Searching TMDB for: {title} ({year})")
        else:
            print(f"  🔍 Searching TMDB for: {title}")

        results = self.query_tmdb_movie(title, year)

        if not results:
            print("  ℹ No TMDB results found")
            return metadata

        # Interactive mode: let user choose
        if self.interactive and len(results) > 1:
            print("\n  TMDB Results:")
            for i, result in enumerate(results[:5], 1):
                release_date = result.get("release_date", "Unknown")
                print(f"    {i}. {result['title']} ({release_date})")
                if result.get("overview"):
                    print(f"       {result['overview'][:100]}...")

            choice = self._query_number("  Select movie (1-5)", len(results))
            selected = results[choice - 1]
        else:
            # Auto-select first result
            selected = results[0]
            print(
                f"  ✓ Auto-selected: {selected['title']} ({selected.get('release_date', 'N/A')})"
            )

        # Update metadata with TMDB data
        metadata["title"] = selected.get("original_title", metadata["title"])
        metadata["description"] = selected.get("overview", metadata.get("description"))
        metadata["date"] = selected.get("release_date", metadata.get("date"))
        metadata["tmdb_id"] = selected.get("id")
        metadata["tmdb_rating"] = selected.get("vote_average")
        metadata["tmdb_votes"] = selected.get("vote_count")
        metadata["tmdb_popularity"] = selected.get("popularity")
        metadata["original_language"] = selected.get("original_language")
        metadata["tagline"] = selected.get("tagline")

        # Download backdrop if available
        if selected.get("backdrop_path") and not metadata.get("backdrop_path"):
            print("  🖼️  Downloading backdrop from TMDB...")
            backdrop = self.download_tmdb_image(selected["backdrop_path"], "original")
            if backdrop:
                metadata["backdrop_path"] = backdrop
                print("  ✓ Downloaded backdrop")
            else:
                print("  ⚠️  Failed to download backdrop")

        # Get cast information
        print("  🎭 Fetching cast information...")
        cast = self.get_tmdb_cast(selected["id"])
        if cast:
            print(f"  ✓ Found {len(cast)} cast members")
            cast_tags = []
            for i, actor in enumerate(cast, 1):
                cast_tags.append(actor["name"])

                # Download actor profile image
                if actor.get("profile_path"):
                    print(
                        f"  📥 Downloading profile {i}/{len(cast)}: {actor['name']}..."
                    )
                    profile = self.download_tmdb_image(actor["profile_path"])
                    if profile:
                        if "cast_profiles" not in metadata:
                            metadata["cast_profiles"] = {}
                        metadata["cast_profiles"][actor["name"]] = profile
                        print(f"  ✓ Downloaded {actor['name']} profile")
                    else:
                        print(f"  ⚠️  Failed to download {actor['name']} profile")

            # Add cast to tags
            existing_tags = metadata.get("tags", [])
            metadata["tags"] = list(set(existing_tags + cast_tags))
            print(f"  ✓ Added cast: {', '.join(cast_tags)}")
        else:
            print("  ℹ️  No cast information found")

        self.stats["metadata_generated"] += 1
        print("  ✓ Metadata enrichment complete")
        return metadata

    def enrich_series_with_tmdb(self, series_name, year=None):
        """
        Search TMDB for TV series and return metadata.
        Returns dict with series info or None if not found.
        """
        if self.skip_metadata:
            return None

        if not self.tmdb_key:
            print("  ℹ TMDB API key not configured, skipping enrichment")
            return None

        print(f"  🔍 Searching TMDB TV for: {series_name}")

        try:
            # Search for TV series
            url = f"{self.tmdb_api_url}/3/search/tv"
            params = {
                "api_key": self.tmdb_key,
                "query": series_name,
                "language": "en-US",
            }
            if year:
                params["first_air_date_year"] = year

            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()

            if not data.get("results"):
                print("  ℹ No TMDB TV results found")
                return None

            results = data["results"]

            # Interactive mode or auto-select
            if self.interactive and len(results) > 1:
                print("\n  TMDB TV Results:")
                for i, result in enumerate(results[:5], 1):
                    first_air = result.get("first_air_date", "Unknown")
                    print(f"    {i}. {result['name']} ({first_air})")
                    if result.get("overview"):
                        print(f"       {result['overview'][:100]}...")

                choice = self._query_number(
                    "  Select series (1-5)", min(5, len(results))
                )
                selected = results[choice - 1]
            else:
                selected = results[0]
                print(
                    f"  ✓ Auto-selected: {selected['name']} ({selected.get('first_air_date', 'N/A')})"
                )

            # Get detailed series information
            series_id = selected["id"]
            detail_url = f"{self.tmdb_api_url}/3/tv/{series_id}"
            detail_params = {"api_key": self.tmdb_key, "language": "en-US"}
            detail_response = requests.get(detail_url, params=detail_params, timeout=10)
            detail_response.raise_for_status()
            series_detail = detail_response.json()

            # Extract genres
            genres = [g["name"] for g in series_detail.get("genres", [])]

            # Download cover if available
            cover_path = None
            if series_detail.get("poster_path"):
                cover_path = self.download_tmdb_image(series_detail["poster_path"])
                if cover_path:
                    print("  ✓ Downloaded series poster")

            return {
                "name": series_detail.get("name", series_name),
                "description": series_detail.get("overview", ""),
                "date": series_detail.get("first_air_date"),
                "genres": genres,
                "tmdb_id": series_id,
                "cover_path": cover_path,
                "seasons_count": series_detail.get("number_of_seasons", 0),
            }

        except Exception as e:
            print(f"  ⚠ TMDB TV search error: {e}")
            return None

    def enrich_episode_with_tmdb(self, tmdb_series_id, season_num, episode_num):
        """
        Get episode details from TMDB.
        Returns dict with episode info or None if not found.
        """
        if self.skip_metadata:
            return None

        if not self.tmdb_key:
            return None

        try:
            url = f"{self.tmdb_api_url}/3/tv/{tmdb_series_id}/season/{season_num}/episode/{episode_num}"
            params = {"api_key": self.tmdb_key, "language": "en-US"}

            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            episode = response.json()

            # Download episode still (cover) if available
            cover_path = None
            if episode.get("still_path"):
                cover_path = self.download_tmdb_image(episode["still_path"], "original")
                if cover_path:
                    print("  ✓ Downloaded episode still")

            return {
                "title": episode.get("name", f"Episode {episode_num}"),
                "description": episode.get("overview", ""),
                "date": episode.get("air_date"),
                "episode_number": episode.get("episode_number", episode_num),
                "cover_path": cover_path,
            }

        except Exception as e:
            print(f"  ⚠ TMDB episode details error: {e}")
            return None

    def get_or_create_media(self, series_info):
        """
        Get or create Media (TV Series) from series info.
        Returns tuple (media, created).
        """
        series_name = series_info["name"]
        is_anime = series_info.get("is_anime", False)

        if self.verify:
            print(f"  [VERIFY] Would get or create TV Series: {series_name}")
            # Return dummy media object

            class DummyMedia:
                def __init__(self, name):
                    self.name = name
                    self.pk = 1
                    self.genre = MagicMock()
                    self.hidden = False
                    self.cover = None

                def save(self):
                    pass

            # Since I can't easily import MagicMock, let's just use a simple object
            dummy = DummyMedia(series_name)
            # Add a fake genre add method
            dummy.genre.add = lambda *x: None
            return dummy, True

        # Try to find existing Media by name
        try:
            media = Media.objects.get(name=series_name)
            print(f"  ✓ Found existing series: {series_name}")
            return media, False
        except Media.DoesNotExist:
            pass

        # Never guess a destination if the operator explicitly selected a library.
        root = settings.CONTENT_HASH_ANIME if is_anime else settings.CONTENT_HASH_TVSHOWS
        if root:
            try:
                content = Content.objects.get(hash=root)
            except Content.DoesNotExist as exc:
                raise CommandError("Configured series library does not exist. Check CONTENT_HASH settings.") from exc
        else:
            name = "Animes" if is_anime else "TV Shows"
            content, _ = Content.objects.get_or_create(name=name, hidden=False)

        # Create Media
        media = Media.objects.create(
            content=content,
            name=series_name,
            description=series_info.get("description", ""),
            date=series_info.get("date"),
            hidden=False,
        )

        # Upload cover if available
        if series_info.get("cover_path"):
            cover_url = self.upload_to_s3(series_info["cover_path"], delete=True)
            if cover_url:
                media.cover = cover_url
                media.save()

        # Add genres
        for genre_name in series_info.get("genres", []):
            genre, _ = Genre.objects.get_or_create(
                name=genre_name, defaults={"hidden": False}
            )
            media.genre.add(genre)

        self.stats["series_created"] += 1
        print(f"  ✓ Created series: {series_name}")
        return media, True

    def enrich_anime_with_tmdb(self, anime_name, year=None):
        """
        Search TMDB for anime (using TV search with anime genre filter).
        Returns dict with anime series info or None if not found.
        """
        if self.skip_metadata:
            return None

        if not self.tmdb_key:
            print("  ℹ TMDB API key not configured, skipping enrichment")
            return None

        print(f"  🎌 Searching TMDB for anime: {anime_name}")

        try:
            # Search for TV series
            url = f"{self.tmdb_api_url}/3/search/tv"
            params = {
                "api_key": self.tmdb_key,
                "query": anime_name,
                "language": "en-US",
            }
            if year:
                params["first_air_date_year"] = year

            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()

            if not data.get("results"):
                print("  ℹ No TMDB results found for anime")
                return None

            results = data["results"]

            # Filter for animation/anime (genre_ids include 16 for Animation)
            # Also check origin_country for JP (Japan)
            anime_results = []
            for result in results:
                genre_ids = result.get("genre_ids", [])
                origin_country = result.get("origin_country", [])

                # Prefer results that are Animation (16) and/or from Japan
                if 16 in genre_ids or "JP" in origin_country:
                    anime_results.append(result)

            # If no anime-specific results, use all results
            if not anime_results:
                anime_results = results
                print("  ⚠️  No anime-specific results, using general TV results")

            # Interactive mode or auto-select
            if self.interactive and len(anime_results) > 1:
                print("\n  TMDB Anime Results:")
                for i, result in enumerate(anime_results[:5], 1):
                    first_air = result.get("first_air_date", "Unknown")
                    origin = ", ".join(result.get("origin_country", ["Unknown"]))
                    print(f"    {i}. {result['name']} ({first_air}) [{origin}]")
                    if result.get("overview"):
                        print(f"       {result['overview'][:100]}...")

                choice = self._query_number(
                    "  Select anime (1-5)", min(5, len(anime_results))
                )
                selected = anime_results[choice - 1]
            else:
                selected = anime_results[0]
                origin = ", ".join(selected.get("origin_country", ["Unknown"]))
                print(
                    f"  ✓ Auto-selected: {selected['name']} ({selected.get('first_air_date', 'N/A')}) [{origin}]"
                )

            # Get detailed series information
            series_id = selected["id"]
            detail_url = f"{self.tmdb_api_url}/3/tv/{series_id}"
            detail_params = {"api_key": self.tmdb_key, "language": "en-US"}
            detail_response = requests.get(detail_url, params=detail_params, timeout=10)
            detail_response.raise_for_status()
            series_detail = detail_response.json()

            # Extract genres
            genres = [g["name"] for g in series_detail.get("genres", [])]

            # Download cover if available
            cover_path = None
            if series_detail.get("poster_path"):
                cover_path = self.download_tmdb_image(series_detail["poster_path"])
                if cover_path:
                    print("  ✓ Downloaded anime poster")

            return {
                "name": series_detail.get("name", anime_name),
                "description": series_detail.get("overview", ""),
                "date": series_detail.get("first_air_date"),
                "genres": genres,
                "tmdb_id": series_id,
                "cover_path": cover_path,
                "seasons_count": series_detail.get("number_of_seasons", 1),
                "is_anime": True,
            }

        except Exception as e:
            print(f"  ⚠ TMDB anime search error: {e}")
            return None

    def get_or_create_season(self, media, season_number):
        """
        Get or create Season for a Media.
        Returns tuple (season, created).
        """
        if self.verify:
            print(f"  [VERIFY] Would get or create Season: {season_number}")
            season = MagicMock()
            season.pk = 1
            season.number = season_number
            return season, True

        try:
            season = Season.objects.get(media=media, number=season_number)
            return season, False
        except Season.DoesNotExist:
            season = Season.objects.create(
                media=media,
                number=season_number,
                title=f"Season {season_number}",
                hidden=False,
            )
            self.stats["seasons_created"] += 1
            print(f"  ✓ Created Season {season_number}")
            return season, True

    def upload_storyboard(self, path, duration):
        if self.verify:
            return None
        try:
            from core.storyboards import create_storyboard
            return create_storyboard(path, duration, self.helper.upload_file)
        except Exception as exc:
            # A missing thumbnail must never invalidate an otherwise usable import.
            print(f"  Skipping optional storyboard ({type(exc).__name__})")
            return None

    def upload_video(self, filepath):
        if self.item is None:
            return self.upload_to_s3(filepath, delete=True)
        try:
            self.item.status("uploading")
            self.item.video_key = publish_video(self.helper, filepath, self.item.digest)
            self.item.remote_bytes = os.path.getsize(filepath)
            self.item.status("verified")
            return self.item.video_key
        except Exception as exc:
            self.upload_failed = True
            print(f"  ✗ Could not confirm MP4 upload ({type(exc).__name__})")
            return None

    def upload_to_s3(self, filepath, delete=True):
        """Upload file to S3 using helper"""
        if self.verify:
            action = "upload and delete" if delete else "upload (keep)"
            print(f"  [VERIFY] Would {action} to S3: {os.path.basename(filepath)}")
            return f"s3://verify-bucket/{os.path.basename(filepath)}"

        try:
            size = os.path.getsize(filepath) if self.item else None
            result = self.helper.upload_file(filepath, delete=delete)
            if result and self.item:
                self.item.record(filepath, result, size)
            if not result:
                self.upload_failed = True
            if result:
                print(f"  ✓ Uploaded to S3: {os.path.basename(filepath)}")
            return result
        except Exception as e:
            self.upload_failed = True
            print(f"  ✗ S3 upload failed: {e}")
            return None

    @stage_import
    def process_anime_episode(self, filepath, anime_info, working_dir):
        """Process a single anime episode file through the complete pipeline"""
        print(f"\n{'=' * 80}")
        print(f"Processing Anime Episode: {os.path.basename(filepath)}")
        print(f"  Anime: {anime_info['anime_name']}")
        print(f"  Season {anime_info['season']}, Episode {anime_info['episode']}")
        print(f"{'=' * 80}")

        self.reconnect_db()
        self.stats["processed"] += 1

        # Step 1: Sanitize filename
        original_filepath = filepath
        filepath = self.sanitize_filename(filepath)

        # Step 2: Get or create Media and Season
        # Get anime info from TMDB with anime-specific search
        anime_metadata = self.enrich_anime_with_tmdb(anime_info["anime_name"])

        if not anime_metadata:
            print("  ✗ TMDB match required for anime import - skipping")
            self.stats["skipped"] += 1
            return None

        media, media_created = self.get_or_create_media(anime_metadata)
        season, season_created = self.get_or_create_season(media, anime_info["season"])

        # Step 2.5: Check if episode already exists (skip in verify mode)
        existing_episode = None
        if not self.verify:
            existing_episode = Episode.objects.filter(
                season=season, number=anime_info["episode"]
            ).first()

        if existing_episode:
            print(
                f"  ℹ️  Episode already exists: {existing_episode.title} (ID: {existing_episode.pk})"
            )
            audio_tracks = self.upload_audio_sidecars(filepath, original_filepath, existing_episode)
            self.attach_audio_tracks(existing_episode, audio_tracks)
            print("  ⏭️  Skipping to avoid duplication and reprocessing")
            self.stats["skipped"] += 1
            return existing_episode

        # Step 3: Convert video if needed
        converted_path = self.convert_video(filepath, working_dir)
        if not converted_path:
            print("  ✗ Skipping due to conversion failure")
            self.stats["failed"] += 1
            return None

        # Step 4: Extract video information
        video_info = self.extract_video_info(converted_path)
        print(
            f"  📹 Video info: {video_info['width']}x{video_info['height']}, "
            f"{video_info['duration']:.1f}s @ {video_info['frames']:.1f}fps"
        )

        # Step 5: Get episode details from TMDB
        episode_metadata = {}
        if anime_metadata.get("tmdb_id"):
            tmdb_episode = self.enrich_episode_with_tmdb(
                anime_metadata["tmdb_id"],
                anime_info["season"],
                anime_info["episode"],
            )
            if tmdb_episode:
                episode_metadata = tmdb_episode
                self.stats["metadata_generated"] += 1

        # Step 6: Extract cover from video if not from TMDB
        if not episode_metadata.get("cover_path"):
            timestamp = int(video_info["duration"] * 3 / 4)
            cover_path = self.extract_cover_from_video(converted_path, timestamp)
            if cover_path:
                episode_metadata["cover_path"] = cover_path

        # Step 7: Upload cover to S3
        cover_url = None
        if episode_metadata.get("cover_path"):
            cover_url = self.upload_to_s3(episode_metadata["cover_path"], delete=True)

        # Step 8: Check for subtitle file
        subtitle_url = None
        subtitle_path = None
        subtitle_language = "en"
        subtitle_label = "English"
        original_subtitle_path = self.find_subtitle_file(filepath)

        # Fallback to pre-sanitize filename if subtitle used original spacing/symbols.
        if not original_subtitle_path and original_filepath != filepath:
            original_subtitle_path = self.find_subtitle_file(original_filepath)

        if original_subtitle_path:
            parsed_language, parsed_label = self.parse_sidecar_language(
                original_subtitle_path
            )
            if parsed_language != "und":
                subtitle_language = parsed_language[:2]
                subtitle_label = parsed_label
            subtitle_path = self.convert_subtitle(original_subtitle_path, working_dir)

        # If no external subtitle found, try to extract embedded subtitles
        if not subtitle_path:
            subtitle_path = self.extract_embedded_subtitles(converted_path, working_dir)

        if subtitle_path:
            subtitle_url = self.upload_to_s3(subtitle_path, delete=True)

        # Step 8.5: Upload auxiliary audio sidecars
        audio_tracks = self.upload_audio_sidecars(filepath, original_filepath)

        storyboard = self.upload_storyboard(converted_path, video_info["duration"])
        # Step 9: Publish one video at the source resolution.
        video_url = self.upload_video(converted_path)
        if not video_url:
            print("  ✗ Failed to upload video to S3")
            self.stats["failed"] += 1
            return None

        # Step 10: Save to database
        self.reconnect_db()
        if self.verify:
            fallback_title = f"Episode {anime_info['episode']}"
            print(f"  [VERIFY] Would save anime episode to database: {episode_metadata.get('title', fallback_title)}")
            episode = MagicMock()
            episode.title = episode_metadata.get("title", fallback_title)
            episode.pk = 1
            return episode

        try:
            with transaction.atomic():
                # Create or update subtitle
                subtitle_obj = None
                if subtitle_url:
                    subtitle_obj = Subtitle.objects.create(
                        language=subtitle_language,
                        label=subtitle_label,
                        vtt=subtitle_url,
                    )
                    print("  ✓ Saved subtitle")

                # Create new episode
                episode = Episode.objects.create(
                    season=season,
                    number=anime_info["episode"],
                    title=episode_metadata.get(
                        "title", f"Episode {anime_info['episode']}"
                    ),
                    description=episode_metadata.get("description", ""),
                    date=episode_metadata.get("date"),
                    duration=video_info["duration"],
                    frames=video_info["frames"],
                    width=video_info["width"],
                    height=video_info["height"],
                    media=video_url,
                    storyboard=storyboard,
                    cover=cover_url or "",
                    subtitle=subtitle_obj,
                    hidden=False,
                )
                self.attach_audio_tracks(episode, audio_tracks)

                self.stats["animes_imported"] = self.stats.get("animes_imported", 0) + 1
                print(f"  ✓ Saved anime episode to database: {episode.title}")

        except Exception as e:
            print(f"  ✗ Database save failed: {e}")
            self.stats["failed"] += 1
            return None

        # Step 11: Delete original files after successful import
        try:
            if self.verify:
                print(f"  [VERIFY] Would remove staged video: {os.path.basename(filepath)}")
                if original_subtitle_path:
                    print(f"  [VERIFY] Would remove staged subtitle: {os.path.basename(original_subtitle_path)}")
            else:
                if os.path.exists(filepath):
                    os.remove(filepath)
                    self.stats["deleted"] += 1
                    print(f"  🗑️  Removed staged video: {os.path.basename(filepath)}")

                if original_subtitle_path and os.path.exists(original_subtitle_path):
                    os.remove(original_subtitle_path)
                    print(
                        f"  🗑️  Removed staged subtitle: {os.path.basename(original_subtitle_path)}"
                    )

        except Exception as e:
            print(f"  ⚠ Could not delete original files: {e}")

        # Step 12: Delete converted file if different from original
        try:
            if self.verify:
                if converted_path != filepath:
                    print(f"  [VERIFY] Would delete converted file: {os.path.basename(converted_path)}")
            elif converted_path != filepath and os.path.exists(converted_path):
                os.remove(converted_path)
        except Exception as e:
            print(f"  ⚠ Could not delete converted file: {e}")

        print("  ✅ Anime episode processing complete!")
        return episode

    @stage_import
    def process_episode(self, filepath, episode_info, working_dir):
        """Process a single episode file through the complete pipeline"""
        print(f"\n{'=' * 80}")
        print(f"Processing Episode: {os.path.basename(filepath)}")
        print(f"  Series: {episode_info['series_name']}")
        print(f"  Season {episode_info['season']}, Episode {episode_info['episode']}")
        print(f"{'=' * 80}")

        self.reconnect_db()
        self.stats["processed"] += 1

        # Step 1: Sanitize filename
        original_filepath = filepath
        filepath = self.sanitize_filename(filepath)

        # Step 2: Get or create Media and Season
        # First, try to get series info from TMDB
        series_info = self.enrich_series_with_tmdb(episode_info["series_name"])

        if not series_info:
            # Create basic series info if TMDB not found
            series_info = {
                "name": episode_info["series_name"],
                "description": "",
                "date": None,
                "genres": [],
            }

        media, media_created = self.get_or_create_media(series_info)
        season, season_created = self.get_or_create_season(
            media, episode_info["season"]
        )

        # Step 2.5: Check if episode already exists (skip in verify mode)
        existing_episode = None
        if not self.verify:
            existing_episode = Episode.objects.filter(
                season=season, number=episode_info["episode"]
            ).first()

        if existing_episode:
            print(
                f"  ℹ️  Episode already exists: {existing_episode.title} (ID: {existing_episode.pk})"
            )
            audio_tracks = self.upload_audio_sidecars(filepath, original_filepath, existing_episode)
            self.attach_audio_tracks(existing_episode, audio_tracks)
            print("  ⏭️  Skipping to avoid duplication and reprocessing")
            self.stats["skipped"] += 1
            return existing_episode

        # Step 3: Convert video if needed
        converted_path = self.convert_video(filepath, working_dir)
        if not converted_path:
            print("  ✗ Skipping due to conversion failure")
            self.stats["failed"] += 1
            return None

        # Step 4: Extract video information
        video_info = self.extract_video_info(converted_path)
        print(
            f"  📹 Video info: {video_info['width']}x{video_info['height']}, "
            f"{video_info['duration']:.1f}s @ {video_info['frames']:.1f}fps"
        )

        # Step 5: Get episode details from TMDB
        episode_metadata = {}
        if series_info.get("tmdb_id"):
            tmdb_episode = self.enrich_episode_with_tmdb(
                series_info["tmdb_id"],
                episode_info["season"],
                episode_info["episode"],
            )
            if tmdb_episode:
                episode_metadata = tmdb_episode
                self.stats["metadata_generated"] += 1

        # Step 6: Extract cover from video if not from TMDB
        if not episode_metadata.get("cover_path"):
            timestamp = int(video_info["duration"] * 3 / 4)
            cover_path = self.extract_cover_from_video(converted_path, timestamp)
            if cover_path:
                episode_metadata["cover_path"] = cover_path

        # Step 7: Upload cover to S3
        cover_url = None
        if episode_metadata.get("cover_path"):
            cover_url = self.upload_to_s3(episode_metadata["cover_path"], delete=True)

        # Step 8: Check for subtitle file
        subtitle_url = None
        subtitle_path = None
        subtitle_language = "en"
        subtitle_label = "English"
        original_subtitle_path = self.find_subtitle_file(filepath)

        # Fallback to pre-sanitize filename if subtitle used original spacing/symbols.
        if not original_subtitle_path and original_filepath != filepath:
            original_subtitle_path = self.find_subtitle_file(original_filepath)

        if original_subtitle_path:
            parsed_language, parsed_label = self.parse_sidecar_language(
                original_subtitle_path
            )
            if parsed_language != "und":
                subtitle_language = parsed_language[:2]
                subtitle_label = parsed_label
            subtitle_path = self.convert_subtitle(original_subtitle_path, working_dir)

        # If no external subtitle found, try to extract embedded subtitles
        if not subtitle_path:
            subtitle_path = self.extract_embedded_subtitles(converted_path, working_dir)

        if subtitle_path:
            subtitle_url = self.upload_to_s3(subtitle_path, delete=True)

        # Step 8.5: Upload auxiliary audio sidecars
        audio_tracks = self.upload_audio_sidecars(filepath, original_filepath)

        storyboard = self.upload_storyboard(converted_path, video_info["duration"])
        # Step 9: Publish one video at the source resolution.
        video_url = self.upload_video(converted_path)
        if not video_url:
            print("  ✗ Failed to upload video to S3")
            self.stats["failed"] += 1
            return None

        # Step 10: Save to database
        self.reconnect_db()
        if self.verify:
            fallback_title = f"Episode {episode_info['episode']}"
            print(f"  [VERIFY] Would save episode to database: {episode_metadata.get('title', fallback_title)}")
            episode = MagicMock()
            episode.title = episode_metadata.get("title", fallback_title)
            episode.pk = 1
            return episode

        try:
            with transaction.atomic():
                # Create or update subtitle
                subtitle_obj = None
                if subtitle_url:
                    subtitle_obj = Subtitle.objects.create(
                        language=subtitle_language,
                        label=subtitle_label,
                        vtt=subtitle_url,
                    )
                    print("  ✓ Saved subtitle")

                # Create new episode
                episode = Episode.objects.create(
                    season=season,
                    number=episode_info["episode"],
                    title=episode_metadata.get(
                        "title", f"Episode {episode_info['episode']}"
                    ),
                    description=episode_metadata.get("description", ""),
                    date=episode_metadata.get("date"),
                    duration=video_info["duration"],
                    frames=video_info["frames"],
                    width=video_info["width"],
                    height=video_info["height"],
                    media=video_url,
                    storyboard=storyboard,
                    cover=cover_url or "",
                    subtitle=subtitle_obj,
                    hidden=False,
                )
                self.attach_audio_tracks(episode, audio_tracks)

                self.stats["episodes_imported"] += 1
                print(f"  ✓ Saved episode to database: {episode.title}")

        except Exception as e:
            print(f"  ✗ Database save failed: {e}")
            self.stats["failed"] += 1
            return None

        # Step 11: Delete original files after successful import
        try:
            if self.verify:
                print(f"  [VERIFY] Would remove staged video: {os.path.basename(filepath)}")
                if original_subtitle_path:
                    print(f"  [VERIFY] Would remove staged subtitle: {os.path.basename(original_subtitle_path)}")
            else:
                if os.path.exists(filepath):
                    os.remove(filepath)
                    self.stats["deleted"] += 1
                    print(f"  🗑️  Removed staged video: {os.path.basename(filepath)}")

                if original_subtitle_path and os.path.exists(original_subtitle_path):
                    os.remove(original_subtitle_path)
                    print(
                        f"  🗑️  Removed staged subtitle: {os.path.basename(original_subtitle_path)}"
                    )

        except Exception as e:
            print(f"  ⚠ Could not delete original files: {e}")

        # Step 12: Delete converted file if different from original
        try:
            if self.verify:
                if converted_path != filepath:
                    print(f"  [VERIFY] Would delete converted file: {os.path.basename(converted_path)}")
            elif converted_path != filepath and os.path.exists(converted_path):
                os.remove(converted_path)
        except Exception as e:
            print(f"  ⚠ Could not delete converted file: {e}")

        print("  ✅ Episode processing complete!")
        return episode

    @stage_import
    def process_photo(self, filepath, collection):
        """Process a single photo file"""
        filename = os.path.basename(filepath)
        print(f"  Processing photo: {filename}")
        self.stats["processed"] += 1

        # Check if photo already exists in collection (by filename match perhaps? difficult with uuid names)
        # We'll just upload and add, assuming duplicates are handled by user or we could check hash but that's expensive

        # Upload to S3
        photo_url = self.upload_to_s3(filepath, delete=True)
        if not photo_url:
            print("  ✗ Failed to upload photo")
            self.stats["failed"] += 1
            return None

        if self.verify:
            print("  [VERIFY] Would save photo to database and link to collection")
            photo = MagicMock()
            photo.pk = 1
            return photo

        self.reconnect_db()
        try:
            photo = Photo.objects.create(
                photo=photo_url,
                hidden=collection.hidden
            )
            collection.photos.add(photo)

            # Set as cover if collection has no cover
            if not collection.cover:
                collection.cover = photo_url
                collection.save()
                print("  ✓ Set as collection cover")

            self.stats["photos_imported"] += 1
            self.stats["deleted"] += 1  # upload_to_s3 deletes original if successful
            print("  ✓ Imported photo")
            return photo

        except Exception as e:
            print(f"  ✗ Database save failed: {e}")
            self.stats["failed"] += 1
            return None

    def process_photo_collection(self, collection_path):
        """Process a directory of photos as a collection"""
        collection_name = os.path.basename(collection_path)
        print(f"\n{'=' * 80}")
        print(f"Processing Photo Collection: {collection_name}")
        print(f"{'=' * 80}")

        # Sanitize collection name
        title = collection_name.replace("_", " ").title()

        # Imported galleries are private until explicitly published in the admin.
        is_hidden = True

        if self.verify:
            print(f"  [VERIFY] Would get or create photo collection: {title}")
            collection = MagicMock()
            collection.hidden = is_hidden
            collection.photos = MagicMock()
            collection.photos.add = lambda *x: None
            collection.title = title
            collection.pk = 1
            collection.cover = None
            collection.save = lambda: None
            created = True  # Pretend it's created or got, doesn't matter much
        else:
            self.reconnect_db()
            # Find or create collection
            collection, created = PhotoCollection.objects.get_or_create(
                title=title,
                defaults={"hidden": is_hidden}
            )

        if created:
            self.stats["collections_created"] += 1
            print(f"  ✓ Created collection: {title}")
        else:
            print(f"  ✓ Found existing collection: {title}")
            visibility_changed = not collection.hidden
            if visibility_changed:
                collection.hidden = True
                collection.save(update_fields=["hidden", "modified_date"])
            hidden_photos = collection.photos.filter(hidden=False).update(hidden=True)
            if visibility_changed or hidden_photos:
                print("  ✓ Ensured imported collection is hidden")

        # Find all images
        image_files = []
        for ext in self.SUPPORTED_IMAGE_EXTENSIONS:
            image_files.extend(glob.glob(os.path.join(collection_path, f"*.{ext}")))
            image_files.extend(glob.glob(os.path.join(collection_path, f"*.{ext.upper()}")))

        if not image_files:
            print("  ⚠ No photos found in collection folder")
            return

        print(f"  📸 Found {len(image_files)} photos in {collection_name}")

        for photo_path in image_files:
            try:
                self.process_photo(photo_path, collection)
            except KeyboardInterrupt:
                raise
            except Exception as e:
                print(f"  ✗ Error processing {os.path.basename(photo_path)}: {e}")
                self.stats["failed"] += 1

    @stage_import
    def process_movie(self, filepath, working_dir):
        """Process a single movie file through the complete pipeline"""
        print(f"\n{'=' * 80}")
        print(f"Processing: {os.path.basename(filepath)}")
        print(f"{'=' * 80}")

        self.reconnect_db()
        self.stats["processed"] += 1

        # Step 1: Extract metadata from filename BEFORE sanitizing
        original_filename = os.path.basename(filepath)
        filename_meta = self.extract_metadata_from_filename(original_filename)
        print("  📝 Extracted from filename:")
        print(f"     Title: {filename_meta['title']}")
        print(f"     Tags: {filename_meta['tags']}")
        print(f"     Genres: {filename_meta['genres']}")

        # Step 2: Sanitize filename
        original_filepath = filepath
        filepath = self.sanitize_filename(filepath)

        # Step 3: Extract metadata from file tags
        file_meta = self.extract_metadata_from_file_tags(filepath)
        if file_meta:
            print("  📝 Extracted from file tags:")
            for key, value in file_meta.items():
                if key != "cover_path":
                    print(f"     {key}: {value}")

        # Step 4: Merge metadata (file tags take precedence)
        metadata = {**filename_meta, **file_meta}

        # Check if file is in "hidden" folder
        is_in_hidden_folder = (
            "/hidden/" in filepath
            or filepath.endswith("/hidden")
            or "/hidden\\" in filepath
        )
        if is_in_hidden_folder:
            print("  🔒 File is in 'hidden' folder - marking as hidden")
            metadata["hidden"] = True

        # Check if file has tags/genres in filename (manual curation pattern)
        has_manual_metadata = bool(filename_meta["tags"] or filename_meta["genres"])
        if has_manual_metadata:
            print("  ℹ️  Manual metadata detected (tags/genres in filename)")
            print("  ℹ️  Will skip TMDB enrichment")

        if not self.verify:
            if self.item:
                metadata["source_sha256"] = self.item.digest
            else:
                with open(filepath, "rb") as source:
                    metadata["source_sha256"] = hashlib.file_digest(source, "sha256").hexdigest()

            existing = self.find_existing_movie(metadata)
            if existing is not None:
                # A renamed duplicate can bring new tracks. No video conversion,
                # artwork, storyboard or TMDB requests are needed for that case.
                metadata["audio_tracks"] = self.upload_audio_sidecars(filepath, original_filepath, existing)
                if not existing.subtitle_id:
                    subtitle = self.find_subtitle_file(filepath) or self.find_subtitle_file(original_filepath)
                    if subtitle:
                        vtt = self.convert_subtitle(subtitle, working_dir)
                        if vtt:
                            language, label = self.parse_sidecar_language(subtitle)
                            metadata.update(subtitle_language=language.split("-")[0][:2], subtitle_label=label)
                            metadata["subtitle_url"] = self.upload_to_s3(vtt, delete=True)
                if metadata["audio_tracks"] or metadata.get("subtitle_url"):
                    existing = self.attach_movie_extras(existing, metadata)
                self.stats["skipped"] += 1
                return existing

        # Step 5: Convert video if needed
        print("  🔄 Starting video conversion...")
        converted_path = self.convert_video(filepath, working_dir)
        if not converted_path:
            print("  ✗ Skipping due to conversion failure")
            self.stats["failed"] += 1
            return None
        print(f"  ✓ Video converted successfully: {os.path.basename(converted_path)}")

        # Step 6: Extract video information
        print("  🔍 Extracting video information...")
        video_info = self.extract_video_info(converted_path)
        metadata.update(video_info)
        print(
            f"  📹 Video info: {video_info['width']}x{video_info['height']}, "
            f"{video_info['duration']:.1f}s @ {video_info['frames']:.1f}fps"
        )

        # Step 7: Extract cover from the normalized video.
        if not metadata.get("cover_path"):
            cover_path = self.extract_cover_from_video(converted_path, video_info["duration"] * 0.75)
            if cover_path:
                metadata["cover_path"] = cover_path

        # Step 8: Look for subtitle file
        print("  📝 Looking for subtitle files...")
        subtitle_path = None
        original_subtitle_path = self.find_subtitle_file(filepath)

        # Fallback to pre-sanitize filename if subtitle used original spacing/symbols.
        if not original_subtitle_path and original_filepath != filepath:
            original_subtitle_path = self.find_subtitle_file(original_filepath)

        if original_subtitle_path:
            subtitle_path = self.convert_subtitle(original_subtitle_path, working_dir)

        # If no external subtitle found, try to extract embedded subtitles
        if not subtitle_path:
            subtitle_path = self.extract_embedded_subtitles(converted_path, working_dir)

        if subtitle_path:
            metadata["subtitle_path"] = subtitle_path
        else:
            print("  ℹ️  No subtitle file found")

        # Step 8.5: Upload auxiliary audio sidecars
        metadata["audio_tracks"] = self.upload_audio_sidecars(
            filepath, original_filepath
        )

        # Step 9: Enrich with TMDB metadata (skip if hidden or manual metadata exists)
        if (
            not self.skip_metadata
            and not has_manual_metadata
            and not is_in_hidden_folder
        ):
            print("  🎬 Enriching with TMDB metadata...")
            metadata = self.enrich_with_tmdb(metadata)
            print("  ✓ TMDB enrichment complete")
        elif is_in_hidden_folder:
            print("  ⏭️  Skipping TMDB enrichment (hidden file)")
        elif has_manual_metadata:
            print("  ⏭️  Skipping TMDB enrichment (using manual metadata)")

        if original_subtitle_path:
            language, label = self.parse_sidecar_language(original_subtitle_path)
            language = language.split("-")[0]
            if len(language) == 2:
                metadata.update(subtitle_language=language, subtitle_label=label)

        # Recheck after conversion in case another importer committed this movie.
        if not self.verify:
            self.reconnect_db()
            existing = self.find_existing_movie(metadata)
            if existing is not None:
                if subtitle_path and not existing.subtitle_id:
                    metadata["subtitle_url"] = self.upload_to_s3(subtitle_path, delete=True)
                self.attach_movie_extras(existing, metadata)
                self.stats["skipped"] += 1
                return existing

        metadata["storyboard"] = self.upload_storyboard(converted_path, video_info["duration"])
        # Step 10: Publish one video at the source resolution.
        media_url = self.upload_video(converted_path)
        if not media_url:
            print("  ✗ Failed to upload media")
            self.stats["failed"] += 1
            return None

        metadata["media_url"] = media_url

        # Step 11: Upload cover to S3
        if metadata.get("cover_path"):
            print("  ☁️  Uploading cover to S3...")
            cover_url = self.upload_to_s3(metadata["cover_path"], delete=True)
            metadata["cover_url"] = cover_url

        # Step 12: Upload backdrop to S3
        if metadata.get("backdrop_path"):
            print("  ☁️  Uploading backdrop to S3...")
            backdrop_url = self.upload_to_s3(metadata["backdrop_path"], delete=True)
            metadata["backdrop_url"] = backdrop_url

        # Step 13: Upload subtitle to S3
        if metadata.get("subtitle_path"):
            print("  ☁️  Uploading subtitle to S3...")
            subtitle_url = self.upload_to_s3(metadata["subtitle_path"], delete=True)
            metadata["subtitle_url"] = subtitle_url

        # Step 14: Save to database
        print("  💾 Saving to database...")
        try:
            movie = self.save_movie_to_db(metadata)
            if movie:
                print(f"  ✓ Saved to database: {movie.title} (ID: {movie.pk})")
                self.stats["imported"] += 1

                # Step 15: Delete original files after successful import
                try:
                    if self.verify:
                        print(f"  [VERIFY] Would remove staged file: {os.path.basename(filepath)}")
                        if original_subtitle_path:
                            print(f"  [VERIFY] Would remove staged subtitle: {os.path.basename(original_subtitle_path)}")
                    else:
                        deleted_count = 0
                        if os.path.exists(filepath):
                            os.remove(filepath)
                            print(
                                f"  🗑️  Removed staged file: {os.path.basename(filepath)}"
                            )
                            deleted_count += 1

                        # Also delete original subtitle file if it exists
                        if original_subtitle_path and os.path.exists(
                            original_subtitle_path
                        ):
                            os.remove(original_subtitle_path)
                            print(
                                f"  🗑️  Removed staged subtitle: {os.path.basename(original_subtitle_path)}"
                            )
                            deleted_count += 1

                        self.stats["deleted"] += deleted_count
                except Exception as delete_error:
                    print(f"  ⚠ Could not delete original file: {delete_error}")
                    # Don't fail the entire process if deletion fails

                return movie
            else:
                # Movie already exists (duplicate detected)
                self.stats["skipped"] += 1
                return None
        except Exception as e:
            print(f"  ✗ Database save failed: {e}")
            self.stats["failed"] += 1
            return None

    @staticmethod
    def find_existing_movie(metadata):
        # Titles (even title + date or runtime) do not identify a file. Rows
        # without a verified source digest cannot justify skipping an import.
        digest = metadata.get("source_sha256")
        if not digest:
            return None
        return Movie.objects.filter(
            source_sha256=digest, hidden=metadata.get("hidden", False)
        ).exclude(media="").exclude(media__isnull=True).first()

    @transaction.atomic
    def attach_movie_extras(self, existing, metadata):
        movie = Movie.objects.select_for_update().get(pk=existing.pk)
        self.attach_audio_tracks(movie, metadata.get("audio_tracks", []))
        if metadata.get("subtitle_url") and not movie.subtitle_id:
            movie.subtitle = Subtitle.objects.create(
                language=metadata.get("subtitle_language", "en"),
                label=metadata.get("subtitle_label", "English"), vtt=metadata["subtitle_url"],
            )
            movie.save(update_fields=["subtitle", "modified_date"])
        return movie

    def save_movie_to_db(self, metadata):
        """Save movie to database with all relationships"""
        # Transcode and upload can outlive idle_session_timeout. Reconnect
        # immediately before the first query so the row is actually written.
        self.reconnect_db()
        if self.verify:
            print(f"  [VERIFY] Would save movie to database: {metadata['title']}")
            movie = MagicMock()
            movie.title = metadata["title"]
            movie.pk = 1
            movie.tagline = metadata.get("tagline", "")
            return movie

        existing = self.find_existing_movie(metadata)
        if existing is not None:
            return self.attach_movie_extras(existing, metadata)

        with transaction.atomic():
            # Create or get subtitle
            subtitle = None
            if metadata.get("subtitle_url"):
                print("  📝 Creating subtitle record...")
                subtitle = Subtitle.objects.create(
                    language=metadata.get("subtitle_language", "en"),
                    label=metadata.get("subtitle_label", "English"), vtt=metadata["subtitle_url"]
                )

            # Create movie
            print(f"  🎬 Creating movie record: {metadata['title']}")
            movie = Movie.objects.create(
                source_sha256=metadata.get("source_sha256"),
                title=metadata["title"],
                description=metadata.get("description", ""),
                date=metadata.get("date"),
                duration=metadata.get("duration", 0),
                frames=metadata.get("frames", 0),
                width=metadata.get("width", 0),
                height=metadata.get("height", 0),
                cover=metadata.get("cover_url", ""),
                backdrop=metadata.get("backdrop_url", ""),
                media=metadata.get("media_url", ""),
                storyboard=metadata.get("storyboard"),
                subtitle=subtitle,
                hidden=metadata.get("hidden", False),
                metadata=True,
                tagline=metadata.get("tagline", ""),
                tmdb_rating=metadata.get("tmdb_rating"),
                tmdb_votes=metadata.get("tmdb_votes"),
                tmdb_popularity=metadata.get("tmdb_popularity"),
                original_language=metadata.get("original_language", ""),
            )
            self.attach_audio_tracks(movie, metadata.get("audio_tracks", []))

            # Add genres
            for genre_name in metadata.get("genres", []):
                genre, created = Genre.objects.get_or_create(
                    name=genre_name, defaults={"hidden": metadata.get("hidden", False)}
                )
                movie.genre.add(genre)
                if created:
                    print(f"    ✓ Created genre: {genre_name}")
                else:
                    print(f"    ✓ Using genre: {genre_name}")

            # Add tags (including cast)
            for tag_name in metadata.get("tags", []):
                tag, created = Tag.objects.get_or_create(
                    name=tag_name, defaults={"hidden": metadata.get("hidden", False)}
                )

                # Upload cast profile if available (only for TMDB cast)
                if metadata.get("cast_profiles", {}).get(tag_name):
                    profile_path = metadata["cast_profiles"][tag_name]
                    profile_url = self.upload_to_s3(profile_path, delete=True)
                    if profile_url and not tag.cover:
                        tag.cover = profile_url
                        tag.save()

                movie.tag.add(tag)
                if created:
                    print(f"    ✓ Created tag: {tag_name}")
                else:
                    print(f"    ✓ Using tag: {tag_name}")

            return movie

    def _query_number(self, question, max_val):
        """Interactive prompt for number selection"""
        while True:
            try:
                sys.stdout.write(f"{question} [1-{max_val}]: ")
                choice = input().strip()
                choice = int(choice)
                if 1 <= choice <= max_val:
                    return choice
                print(f"Please enter a number between 1 and {max_val}")
            except ValueError:
                print("Please enter a valid number")
            except KeyboardInterrupt:
                sys.exit(0)

    def _query_yes_no(self, question, default="yes"):
        """Interactive yes/no prompt"""
        valid = {"yes": True, "y": True, "ye": True, "no": False, "n": False}
        prompt = " [Y/n] " if default == "yes" else " [y/N] "

        while True:
            try:
                sys.stdout.write(question + prompt)
                choice = input().lower().strip()
                if choice == "":
                    return valid[default]
                elif choice in valid:
                    return valid[choice]
                print("Please respond with 'yes' or 'no' (or 'y' or 'n')")
            except KeyboardInterrupt:
                sys.exit(0)

    def find_episode_matches(self, series_name, season_number, episode_number):
        """Find episode records across duplicate/case-varied series records."""
        series_qs = Media.objects.filter(name__iexact=series_name)
        if not series_qs.exists():
            normalized = re.sub(r"[^a-z0-9]+", "", series_name.lower())
            series_ids = [
                media.pk
                for media in Media.objects.filter(name__icontains=series_name[:4])
                if re.sub(r"[^a-z0-9]+", "", media.name.lower()) == normalized
            ]
            series_qs = Media.objects.filter(pk__in=series_ids)

        if not series_qs.exists():
            return []

        return list(
            Episode.objects.filter(
                season__media__in=series_qs,
                season__number=season_number,
                number=episode_number,
            )
            .select_related("season__media", "subtitle")
            .distinct()
        )

    @stage_import
    def process_standalone_subtitle(self, filepath, working_dir="/app/tmp"):
        """Process a standalone subtitle (.srt or .vtt) by matching it to an existing Movie, Episode, or Anime."""
        filename = os.path.basename(filepath)
        media_filename = self.strip_sidecar_language_suffix(filename)
        language, label = self.parse_sidecar_language(filepath)
        self.stats["processed"] = self.stats.get("processed", 0) + 1

        media_type = None
        media_info = None

        # 1. Detect media type and parse info
        if self.detect_anime_pattern(media_filename):
            media_type = "anime"
            media_info = self.parse_anime_info(media_filename)
            print(f"  🎌 Detected as Anime: {media_info['anime_name']} S{media_info['season']:02d}E{media_info['episode']:02d}")
        elif self.detect_episode_pattern(media_filename):
            media_type = "episode"
            media_info = self.parse_episode_info(media_filename)
            print(f"  📺 Detected as Episode: {media_info['series_name']} S{media_info['season']:02d}E{media_info['episode']:02d}")
        else:
            media_type = "movie"
            metadata = self.extract_metadata_from_filename(media_filename)
            media_info = {"title": metadata.get("title", ""), "year": metadata.get("year")}
            print(f"  🎬 Detected as Movie: {media_info['title']} ({media_info['year'] or 'Unknown Year'})")

        # 2. Query Database
        self.reconnect_db()
        media_obj = None
        media_objects = []

        if media_type in ["anime", "episode"]:
            try:
                series_name = media_info['anime_name'] if media_type == "anime" else media_info['series_name']
                media_objects = self.find_episode_matches(
                    series_name,
                    media_info["season"],
                    media_info["episode"],
                )
                media_obj = media_objects[0] if media_objects else None
            except Exception as e:
                print(f"  ✗ Database error querying episode: {e}")

        elif media_type == "movie":
            try:
                if media_info.get("year"):
                    media_obj = Movie.objects.filter(title__iexact=media_info["title"], date__year=media_info["year"]).first()
                if not media_obj:
                    media_obj = Movie.objects.filter(title__iexact=media_info["title"]).first()
                if media_obj:
                    media_objects = [media_obj]
            except Exception as e:
                print(f"  ✗ Database error querying movie: {e}")

        if not media_objects:
            print(f"  ✗ Cannot find matching {media_type} for subtitle in database. Skipped.")
            self.stats["skipped"] = self.stats.get("skipped", 0) + 1
            return None

        # 3. Check if subtitle is already attached (optional logic)
        for target in media_objects:
            if target.subtitle_id:
                print(
                    f"  ℹ️  {media_type.capitalize()} '{target.title}' already has "
                    "a subtitle. Replacing with uploaded sidecar."
                )

        if self.verify:
            target_ids = ", ".join(str(target.pk) for target in media_objects)
            print(
                f"  [VERIFY] Would convert/upload subtitle and attach to "
                f"{len(media_objects)} {media_type}(s): {target_ids}"
            )
            return media_objects[0]

        # 4. Convert Subtitle
        converted_path = self.convert_subtitle(filepath, working_dir)
        if not converted_path:
            print("  ✗ Subtitle conversion failed")
            self.stats["failed"] = self.stats.get("failed", 0) + 1
            return None

        # 5. Upload to S3
        subtitle_url = self.upload_to_s3(converted_path, delete=True)
        if not subtitle_url:
            print("  ✗ Subtitle upload failed")
            self.stats["failed"] = self.stats.get("failed", 0) + 1
            return None

        # 6. Create Subtitle DB Object and attach
        try:
            with transaction.atomic():
                for target in media_objects:
                    subtitle = Subtitle.objects.create(
                        language=language[:2] if language != "und" else "en",
                        label=label,
                        vtt=subtitle_url,
                    )

                    target.subtitle = subtitle
                    target.save()

                    print(
                        f"  ✓ Subtitle attached to {media_type.capitalize()}: "
                        f"{target.title} (ID: {target.pk})"
                    )
                    self.stats["subtitles_imported"] = self.stats.get("subtitles_imported", 0) + 1

                # Clean original file
                if os.path.exists(filepath):
                    os.remove(filepath)
                    print(f"  🗑️  Removed staged subtitle: {filename}")

                return media_objects[0]
        except Exception as e:
            print(f"  ✗ Database save failed: {e}")
            self.stats["failed"] = self.stats.get("failed", 0) + 1
            return None

    @stage_import
    def process_standalone_audio(self, filepath):
        """Process an audio sidecar by matching it to an existing Movie or Episode."""
        filename = os.path.basename(filepath)
        media_filename = self.strip_sidecar_language_suffix(filename)
        language, label = self.parse_sidecar_language(filepath)
        self.stats["processed"] = self.stats.get("processed", 0) + 1
        self.reconnect_db()

        media_type = None
        media_info = None

        if self.detect_anime_pattern(media_filename):
            media_type = "anime"
            media_info = self.parse_anime_info(media_filename)
            print(
                f"  🎌 Detected audio for Anime: {media_info['anime_name']} "
                f"S{media_info['season']:02d}E{media_info['episode']:02d}"
            )
        elif self.detect_episode_pattern(media_filename):
            media_type = "episode"
            media_info = self.parse_episode_info(media_filename)
            print(
                f"  📺 Detected audio for Episode: {media_info['series_name']} "
                f"S{media_info['season']:02d}E{media_info['episode']:02d}"
            )
        else:
            media_type = "movie"
            metadata = self.extract_metadata_from_filename(media_filename)
            media_info = {
                "title": metadata.get("title", ""),
                "year": metadata.get("year"),
            }
            print(
                f"  🎬 Detected audio for Movie: {media_info['title']} "
                f"({media_info['year'] or 'Unknown Year'})"
            )

        media_obj = None
        media_objects = []
        if media_type in ["anime", "episode"]:
            try:
                series_name = (
                    media_info["anime_name"]
                    if media_type == "anime"
                    else media_info["series_name"]
                )
                media_objects = self.find_episode_matches(
                    series_name,
                    media_info["season"],
                    media_info["episode"],
                )
                media_obj = media_objects[0] if media_objects else None
            except Exception as e:
                print(f"  ✗ Database error querying episode: {e}")
        else:
            try:
                if media_info.get("year"):
                    media_obj = Movie.objects.filter(
                        title__iexact=media_info["title"],
                        date__year=media_info["year"],
                    ).first()
                if not media_obj:
                    media_obj = Movie.objects.filter(
                        title__iexact=media_info["title"]
                    ).first()
                if media_obj:
                    media_objects = [media_obj]
            except Exception as e:
                print(f"  ✗ Database error querying movie: {e}")

        if not media_objects:
            print(f"  ✗ Cannot find matching {media_type} for audio in database. Skipped.")
            self.stats["skipped"] = self.stats.get("skipped", 0) + 1
            return None

        targets_needing_audio = [
            target
            for target in media_objects
            if not target.audio_tracks.filter(language=language, label=label).exists()
        ]

        if not targets_needing_audio:
            print(
                f"  ℹ️  All matching {media_type}(s) already have audio "
                f"{label} ({language}). Skipping duplicate."
            )
            self.stats["skipped"] = self.stats.get("skipped", 0) + 1
            if not self.verify and os.path.exists(filepath):
                os.remove(filepath)
                print(f"  🗑️  Deleted duplicate audio source: {filename}")
            return media_objects[0]

        if self.verify:
            target_ids = ", ".join(str(target.pk) for target in targets_needing_audio)
            print(
                f"  [VERIFY] Would upload audio and attach to "
                f"{len(targets_needing_audio)} {media_type}(s): {target_ids}"
            )
            return targets_needing_audio[0]

        audio_url = self.upload_to_s3(filepath, delete=True)
        if not audio_url:
            print("  ✗ Audio upload failed")
            self.stats["failed"] = self.stats.get("failed", 0) + 1
            return None

        try:
            with transaction.atomic():
                for target in targets_needing_audio:
                    self.attach_audio_tracks(
                        target,
                        [
                            {
                                "language": language,
                                "label": label,
                                "audio_url": audio_url,
                            }
                        ],
                    )
                return targets_needing_audio[0]
        except Exception as e:
            print(f"  ✗ Database save failed: {e}")
            self.stats["failed"] = self.stats.get("failed", 0) + 1
            return None


class Command(BaseCommand):
    help = "Unified media processing pipeline: convert, analyze, enrich, and import media files"

    def add_arguments(self, parser):
        parser.add_argument("--stable-only", action="store_true", help="Only consume inputs confirmed stable by the scanner")
        parser.add_argument("--reprocess", action="store_true", help="Ignore local import receipts")
        parser.add_argument("--archive-dir", help="Move successful primary inputs outside the inbox")
        parser.add_argument(
            "--verify",
            action="store_true",
            help="Simulate run without side effects (no rename, convert, upload, save)",
        )
        parser.add_argument(
            "--source",
            type=str,
            default="/app/convert",
            help="Source directory containing media files to process",
        )
        parser.add_argument(
            "--working-dir",
            type=str,
            default="/app/tmp",
            help="Working directory for temporary files",
        )
        parser.add_argument(
            "--interactive",
            action="store_true",
            help="Enable interactive mode for manual selection of metadata",
        )
        parser.add_argument(
            "--skip-metadata", action="store_true", help="Skip TMDB metadata enrichment"
        )
        parser.add_argument(
            "--pattern",
            type=str,
            default="*",
            help='File pattern to match (e.g., "*.mp4")',
        )
        parser.add_argument(
            "--tmdb-key",
            type=str,
            default=None,
            help="TMDB API key (overrides default)",
        )

    def handle(self, *args, **options):
        source_dir = options["source"]
        working_dir = options["working_dir"]
        interactive = options["interactive"]
        skip_metadata = options["skip_metadata"]
        pattern = options["pattern"]
        tmdb_key = options["tmdb_key"]
        verify = options["verify"]

        # Ensure directories exist
        if not verify:
            os.makedirs(source_dir, exist_ok=True)
            os.makedirs(working_dir, exist_ok=True)
        else:
            self.stdout.write(self.style.WARNING("🔍 RUNNING IN VERIFY MODE - NO CHANGES WILL BE MADE"))

        # Initialize helper and pipeline
        helper = Helper()
        pipeline = MediaPipeline(
            helper=helper,
            interactive=interactive,
            skip_metadata=skip_metadata,
            tmdb_key=tmdb_key,
            verify=verify,
        )

        if not verify and os.path.realpath(working_dir) == os.path.realpath(source_dir):
            raise CommandError("Use a separate working directory to protect the inbox.")
        pipeline.stage_dir = working_dir
        pipeline.reprocess = options["reprocess"]
        pipeline.stable_only = options["stable_only"]
        pipeline.inbox = os.path.abspath(source_dir)
        pipeline.archive_dir = options["archive_dir"]
        if pipeline.archive_dir and os.path.commonpath([
            os.path.realpath(pipeline.archive_dir), os.path.realpath(source_dir)
        ]) == os.path.realpath(source_dir):
            raise CommandError("Archive must be outside the inbox.")

        self.stdout.write(self.style.SUCCESS("\n" + "=" * 80))
        self.stdout.write(self.style.SUCCESS("🎬 JOHNFLIX MEDIA PIPELINE"))
        self.stdout.write(self.style.SUCCESS("=" * 80))
        self.stdout.write(f"\n📁 Source: {source_dir}")
        self.stdout.write(f"🔧 Working: {working_dir}")
        self.stdout.write(f"🎯 Pattern: {pattern}")
        self.stdout.write(f"💬 Interactive: {'Yes' if interactive else 'No'}")
        self.stdout.write(f"📼 Output: {pipeline.output_mode.upper()} (one video, original resolution)")
        if not verify and not pipeline.archive_dir and settings.MEDIA_CONSUME_INPUTS:
            self.stdout.write("🗑️ New inputs are removed after storage and catalog confirmation.")
        self.stdout.write(f"📊 TMDB: {'Disabled' if skip_metadata else 'Enabled'}\n")

        # Check for organized directory structure
        structured_mode = False
        subdirs = {
            "movies": os.path.join(source_dir, "movies"),
            "tvshows": os.path.join(source_dir, "tvshows"),
            "anime": os.path.join(source_dir, "anime"),
            "photos": os.path.join(source_dir, "photos"),
            "hidden": os.path.join(source_dir, "hidden"),
        }

        for path in subdirs.values():
            if os.path.exists(path):
                structured_mode = True
                break

        if structured_mode:
            self.stdout.write(self.style.SUCCESS("✓ Verified structured directory layout"))

            # 1. Process Photos
            if os.path.exists(subdirs["photos"]):
                self.stdout.write(self.style.SUCCESS("\n" + "=" * 80))
                self.stdout.write(self.style.SUCCESS("📸 PHASE 0: PROCESSING PHOTOS"))
                self.stdout.write(self.style.SUCCESS("=" * 80))

                # Each subdirectory in photos/ is a collection
                collections = [f.path for f in os.scandir(subdirs["photos"]) if f.is_dir()]
                if not collections:
                    # Check if there are loose photos in root of photos/
                    # Treat root as a "Miscellaneous" collection? Or ignore?
                    # Let's treat them as a "Unsorted" collection
                    pipeline.process_photo_collection(subdirs["photos"])
                else:
                    for collection_path in collections:
                        pipeline.process_photo_collection(collection_path)

            # 2. Collect Videos from structured folders
            episodes = []
            animes = []
            movies = []
            standalone_subtitles = []
            standalone_audios = []
            structured_video_files = []

            for folder_key in ["anime", "tvshows", "movies", "hidden"]:
                if os.path.exists(subdirs[folder_key]):
                    for ext in MediaPipeline.SUPPORTED_VIDEO_EXTENSIONS:
                        structured_video_files.extend(
                            glob.glob(
                                os.path.join(subdirs[folder_key], f"**/*.{ext}"),
                                recursive=True,
                            )
                        )

            # Subtitles Folder scanning (combined from all structured folders)
            self.stdout.write("\n🔍 Scanning for subtitle files...")
            for folder_key in ["anime", "tvshows", "movies", "hidden"]:
                if os.path.exists(subdirs[folder_key]):
                    for ext in MediaPipeline.SUPPORTED_SUBTITLE_EXTENSIONS:
                        for filepath in glob.glob(
                            os.path.join(subdirs[folder_key], f"**/*.{ext}"),
                            recursive=True,
                        ):
                            if pipeline.sidecar_matches_any_media(
                                filepath, structured_video_files
                            ):
                                continue
                            standalone_subtitles.append(filepath)

            if standalone_subtitles:
                self.stdout.write(f"  ✓ Found {len(standalone_subtitles)} standalone subtitle file(s)")

            self.stdout.write("\n🔍 Scanning for audio sidecar files...")
            for folder_key in ["anime", "tvshows", "movies", "hidden"]:
                if os.path.exists(subdirs[folder_key]):
                    for ext in MediaPipeline.SUPPORTED_AUDIO_EXTENSIONS:
                        for filepath in glob.glob(
                            os.path.join(subdirs[folder_key], f"**/*.{ext}"),
                            recursive=True,
                        ):
                            if pipeline.sidecar_matches_any_media(
                                filepath, structured_video_files
                            ):
                                continue
                            standalone_audios.append(filepath)

            if standalone_audios:
                self.stdout.write(f"  ✓ Found {len(standalone_audios)} standalone audio file(s)")

            # Anime Folder
            if os.path.exists(subdirs["anime"]):
                self.stdout.write("\n🔍 Scanning anime folder...")
                anime_files = []
                for ext in MediaPipeline.SUPPORTED_VIDEO_EXTENSIONS:
                    anime_files.extend(glob.glob(os.path.join(subdirs["anime"], f"**/*.{ext}"), recursive=True))

                for filepath in anime_files:
                    filename = os.path.basename(filepath)
                    anime_info = pipeline.parse_anime_info(filename)
                    if anime_info:
                        animes.append((filepath, anime_info))
                        self.stdout.write(f"  Item: {filename}")
                    else:
                        self.stdout.write(f"  ⚠ Skipping unrecognized file in anime folder: {filename}")

            # TV Shows Folder
            if os.path.exists(subdirs["tvshows"]):
                self.stdout.write("\n🔍 Scanning tvshows folder...")
                tv_files = []
                for ext in MediaPipeline.SUPPORTED_VIDEO_EXTENSIONS:
                    tv_files.extend(glob.glob(os.path.join(subdirs["tvshows"], f"**/*.{ext}"), recursive=True))

                for filepath in tv_files:
                    filename = os.path.basename(filepath)
                    episode_info = pipeline.parse_episode_info(filename)
                    if episode_info:
                        episodes.append((filepath, episode_info))
                        self.stdout.write(f"  Item: {filename}")
                    else:
                        self.stdout.write(f"  ⚠ Skipping unrecognized file in tvshows folder: {filename}")

            # Movies Folder
            if os.path.exists(subdirs["movies"]):
                self.stdout.write("\n🔍 Scanning movies folder...")
                movie_files = []
                for ext in MediaPipeline.SUPPORTED_VIDEO_EXTENSIONS:
                    movie_files.extend(glob.glob(os.path.join(subdirs["movies"], f"**/*.{ext}"), recursive=True))

                for filepath in movie_files:
                    movies.append(filepath)
                    self.stdout.write(f"  Item: {os.path.basename(filepath)}")

            # Hidden Folder
            if os.path.exists(subdirs["hidden"]):
                self.stdout.write("\n🔍 Scanning hidden folder...")
                hidden_files = []
                for ext in MediaPipeline.SUPPORTED_VIDEO_EXTENSIONS:
                    hidden_files.extend(glob.glob(os.path.join(subdirs["hidden"], f"**/*.{ext}"), recursive=True))

                for filepath in hidden_files:
                    movies.append(filepath)
                    self.stdout.write(f"  Item: {os.path.basename(filepath)}")

        else:
            # Legacy/Flat Mode: Find all video files (recursively) and classify
            self.stdout.write(self.style.WARNING("⚠ No structured folders found (movies, tvshows, anime, photos)"))
            self.stdout.write("🔍 Falling back to automatic classification mode...")

            video_patterns = [
                f"**/*.{ext}" for ext in MediaPipeline.SUPPORTED_VIDEO_EXTENSIONS
            ]
            all_files = []

            for ext_pattern in video_patterns:
                files = glob.glob(os.path.join(source_dir, ext_pattern), recursive=True)
                all_files.extend(files)

            if not all_files:
                self.stdout.write(
                    self.style.WARNING(f"\n⚠ No video files found in {source_dir}")
                )
                return

            self.stdout.write(
                self.style.SUCCESS(f"\n✓ Found {len(all_files)} video file(s) to process\n")
            )

            # Classify files: separate episodes, animes, and movies
            episodes = []
            animes = []
            movies = []
            standalone_subtitles = []
            standalone_audios = []

            # Also scan for subtitles in legacy mode
            subtitle_patterns = [
                f"**/*.{ext}" for ext in MediaPipeline.SUPPORTED_SUBTITLE_EXTENSIONS
            ]
            for ext_pattern in subtitle_patterns:
                for filepath in glob.glob(
                    os.path.join(source_dir, ext_pattern), recursive=True
                ):
                    if pipeline.sidecar_matches_any_media(filepath, all_files):
                        continue
                    standalone_subtitles.append(filepath)

            audio_patterns = [
                f"**/*.{ext}" for ext in MediaPipeline.SUPPORTED_AUDIO_EXTENSIONS
            ]
            for ext_pattern in audio_patterns:
                for filepath in glob.glob(
                    os.path.join(source_dir, ext_pattern), recursive=True
                ):
                    if pipeline.sidecar_matches_any_media(filepath, all_files):
                        continue
                    standalone_audios.append(filepath)

            self.stdout.write("\n🔍 Classifying files...")
            for filepath in all_files:
                filename = os.path.basename(filepath)

                # Check if file is in "hidden" folder - always treat as movie
                if (
                    "/hidden/" in filepath
                    or filepath.endswith("/hidden")
                    or "/hidden\\" in filepath
                ):
                    self.stdout.write(
                        f"  🔒 Hidden file detected: {filename} (treating as movie)"
                    )
                    movies.append(filepath)
                    continue

                # Check if it's an anime first
                if pipeline.detect_anime_pattern(filename):
                    anime_info = pipeline.parse_anime_info(filename)
                    if anime_info:
                        animes.append((filepath, anime_info))
                        self.stdout.write(
                            f"  🎌 Anime: {anime_info['anime_name']} "
                            f"S{anime_info['season']:02d}E{anime_info['episode']:02d}"
                        )
                        continue

                # Check if it's a standard TV episode
                if pipeline.detect_episode_pattern(filename):
                    episode_info = pipeline.parse_episode_info(filename)
                    if episode_info:
                        episodes.append((filepath, episode_info))
                        self.stdout.write(
                            f"  📺 Episode: {episode_info['series_name']} "
                            f"S{episode_info['season']:02d}E{episode_info['episode']:02d}"
                        )
                        continue

                # Otherwise, it's a movie
                movies.append(filepath)

        self.stdout.write(
            f"\n\n📊 Queue: {len(episodes)} episode(s), "
            f"{len(animes)} anime(s), {len(movies)} movie(s), "
            f"{len(standalone_subtitles)} subtitle(s), "
            f"{len(standalone_audios)} audio(s)\n"
        )

        start_time = time.time()

        # PHASE 1: Process episodes first
        if episodes:
            self.stdout.write(self.style.SUCCESS("\n" + "=" * 80))
            self.stdout.write(
                self.style.SUCCESS(f"📺 PHASE 1: PROCESSING {len(episodes)} EPISODE(S)")
            )
            self.stdout.write(self.style.SUCCESS("=" * 80))

            # Group episodes by series
            series_groups = {}
            for filepath, episode_info in episodes:
                series_name = episode_info["series_name"]
                if series_name not in series_groups:
                    series_groups[series_name] = []
                series_groups[series_name].append((filepath, episode_info))

            # Process each series
            for series_name, series_episodes in series_groups.items():
                self.stdout.write(
                    f"\n\n📺 Processing series: {series_name} ({len(series_episodes)} episode(s))"
                )

                for i, (filepath, episode_info) in enumerate(series_episodes, 1):
                    self.stdout.write(
                        f"\n[Episode {i}/{len(series_episodes)}] "
                        f"S{episode_info['season']:02d}E{episode_info['episode']:02d}"
                    )

                    result = None
                    try:
                        result = pipeline.process_episode(filepath, episode_info, working_dir)
                    except KeyboardInterrupt:
                        self.stdout.write(
                            self.style.WARNING("\n\n⚠ Processing interrupted by user")
                        )
                        break
                    except Exception as e:
                        self.stdout.write(
                            self.style.ERROR(f"\n✗ Unexpected error: {e}")
                        )
                        pipeline.stats["failed"] += 1
                        continue

        # PHASE 2: Process animes
        if animes:
            self.stdout.write(self.style.SUCCESS("\n\n" + "=" * 80))
            self.stdout.write(
                self.style.SUCCESS(f"🎌 PHASE 2: PROCESSING {len(animes)} ANIME(S)")
            )
            self.stdout.write(self.style.SUCCESS("=" * 80))

            # Group animes by series
            anime_groups = {}
            for filepath, anime_info in animes:
                anime_name = anime_info["anime_name"]
                if anime_name not in anime_groups:
                    anime_groups[anime_name] = []
                anime_groups[anime_name].append((filepath, anime_info))

            # Process each anime series
            for anime_name, anime_episodes in anime_groups.items():
                self.stdout.write(
                    f"\n\n🎌 Processing anime: {anime_name} ({len(anime_episodes)} episode(s))"
                )

                for i, (filepath, anime_info) in enumerate(anime_episodes, 1):
                    self.stdout.write(
                        f"\n[Episode {i}/{len(anime_episodes)}] "
                        f"S{anime_info['season']:02d}E{anime_info['episode']:02d}"
                    )

                    result = None
                    try:
                        result = pipeline.process_anime_episode(
                            filepath, anime_info, working_dir
                        )
                    except KeyboardInterrupt:
                        self.stdout.write(
                            self.style.WARNING("\n\n⚠ Processing interrupted by user")
                        )
                        break
                    except Exception as e:
                        self.stdout.write(
                            self.style.ERROR(f"\n✗ Unexpected error: {e}")
                        )
                        pipeline.stats["failed"] += 1
                        continue

        # PHASE 3: Process movies
        if movies:
            self.stdout.write(self.style.SUCCESS("\n\n" + "=" * 80))
            self.stdout.write(
                self.style.SUCCESS(f"🎬 PHASE 3: PROCESSING {len(movies)} MOVIE(S)")
            )
            self.stdout.write(self.style.SUCCESS("=" * 80))

            for i, filepath in enumerate(movies, 1):
                self.stdout.write(
                    f"\n[{i}/{len(movies)}] Processing: {os.path.basename(filepath)}"
                )

                result = None
                try:
                    result = pipeline.process_movie(filepath, working_dir)
                except KeyboardInterrupt:
                    self.stdout.write(
                        self.style.WARNING("\n\n⚠ Processing interrupted by user")
                    )
                    break
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f"\n✗ Unexpected error: {e}"))
                    pipeline.stats["failed"] += 1
                    continue

        # PHASE 4: Process standalone subtitles
        if standalone_subtitles:
            self.stdout.write(self.style.SUCCESS("\n\n" + "=" * 80))
            self.stdout.write(
                self.style.SUCCESS(f"📝 PHASE 4: PROCESSING {len(standalone_subtitles)} STANDALONE SUBTITLE(S)")
            )
            self.stdout.write(self.style.SUCCESS("=" * 80))

            for i, filepath in enumerate(standalone_subtitles, 1):
                self.stdout.write(
                    f"\n[{i}/{len(standalone_subtitles)}] Processing subtitle: {os.path.basename(filepath)}"
                )

                try:
                    pipeline.process_standalone_subtitle(filepath, working_dir)
                except KeyboardInterrupt:
                    self.stdout.write(self.style.WARNING("\n\n⚠ Processing interrupted by user"))
                    break
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f"\n✗ Unexpected error: {e}"))
                    pipeline.stats["failed"] += 1
                    continue

        # PHASE 5: Process standalone audio sidecars
        if standalone_audios:
            self.stdout.write(self.style.SUCCESS("\n\n" + "=" * 80))
            self.stdout.write(
                self.style.SUCCESS(
                    f"🎧 PHASE 5: PROCESSING {len(standalone_audios)} STANDALONE AUDIO(S)"
                )
            )
            self.stdout.write(self.style.SUCCESS("=" * 80))

            for i, filepath in enumerate(standalone_audios, 1):
                self.stdout.write(
                    f"\n[{i}/{len(standalone_audios)}] Processing audio: {os.path.basename(filepath)}"
                )

                if not os.path.exists(filepath):
                    self.stdout.write(
                        self.style.WARNING("  ⚠ Audio file already consumed with its video")
                    )
                    continue

                try:
                    pipeline.process_standalone_audio(filepath)
                except KeyboardInterrupt:
                    self.stdout.write(self.style.WARNING("\n\n⚠ Processing interrupted by user"))
                    break
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f"\n✗ Unexpected error: {e}"))
                    pipeline.stats["failed"] += 1
                    continue

        # Clear Redis cache after import
        self.stdout.write(self.style.WARNING("\n🗑️  Clearing Redis cache..."))
        try:
            from shared.cache import redis_cache

            redis_cache.clear_all()
            self.stdout.write(self.style.SUCCESS("✓ Cache cleared successfully"))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"✗ Failed to clear cache: {e}"))

        # Print summary
        elapsed_time = time.time() - start_time

        self.stdout.write(self.style.SUCCESS("\n\n" + "=" * 80))
        self.stdout.write(self.style.SUCCESS("📊 PROCESSING SUMMARY"))
        self.stdout.write(self.style.SUCCESS("=" * 80))
        self.stdout.write(f"\n⏱️  Total time: {elapsed_time:.1f}s")
        self.stdout.write("\n📊 Statistics:")
        self.stdout.write(f"   • Processed: {pipeline.stats['processed']}")
        self.stdout.write(f"   • Converted: {pipeline.stats['converted']}")
        self.stdout.write(
            f"   • Metadata enriched: {pipeline.stats['metadata_generated']}"
        )

        # Series statistics
        if pipeline.stats["episodes_imported"] > 0:
            self.stdout.write("\n📺 Series:")
            self.stdout.write(
                f"   • Series created: {pipeline.stats['series_created']}"
            )
            self.stdout.write(
                f"   • Seasons created: {pipeline.stats['seasons_created']}"
            )
            self.stdout.write(
                f"   • Episodes imported: {pipeline.stats['episodes_imported']}"
            )

        # Anime statistics
        if pipeline.stats.get("animes_imported", 0) > 0:
            self.stdout.write("\n🎌 Animes:")
            self.stdout.write(
                f"   • Episodes imported: {pipeline.stats['animes_imported']}"
            )

        # Photo statistics
        if pipeline.stats.get("photos_imported", 0) > 0:
            self.stdout.write("\n📸 Photos:")
            self.stdout.write(
                f"   • Collections created: {pipeline.stats['collections_created']}"
            )
            self.stdout.write(
                f"   • Photos imported: {pipeline.stats['photos_imported']}"
            )

        # Movie statistics
        self.stdout.write("\n🎬 Movies:")
        self.stdout.write(f"   • Imported: {pipeline.stats['imported']}")

        # General statistics
        self.stdout.write("\n� Subtitles:")
        self.stdout.write(f"   • Standalone parsed: {pipeline.stats.get('subtitles_imported', 0)}")
        self.stdout.write("\n🎧 Audio:")
        self.stdout.write(f"   • Tracks attached: {pipeline.stats.get('audio_imported', 0)}")

        self.stdout.write("\n�🗑️  Cleanup:")
        self.stdout.write(f"   • Inbox files removed: {pipeline.stats['inputs_removed']}")
        self.stdout.write(f"   • Failed: {pipeline.stats['failed']}")
        self.stdout.write(f"   • Skipped: {pipeline.stats['skipped']}\n")

        # Success messages
        total_imported = (
            pipeline.stats["imported"]
            + pipeline.stats["episodes_imported"]
            + pipeline.stats.get("animes_imported", 0)
            + pipeline.stats.get("photos_imported", 0)
            + pipeline.stats.get("audio_imported", 0)
        )
        if total_imported > 0 or pipeline.stats.get("subtitles_imported", 0) > 0:
            success_msg = []
            if pipeline.stats["episodes_imported"] > 0:
                success_msg.append(f"{pipeline.stats['episodes_imported']} episode(s)")
            if pipeline.stats.get("animes_imported", 0) > 0:
                success_msg.append(f"{pipeline.stats['animes_imported']} anime(s)")
            if pipeline.stats["imported"] > 0:
                success_msg.append(f"{pipeline.stats['imported']} movie(s)")
            if pipeline.stats.get("photos_imported", 0) > 0:
                success_msg.append(f"{pipeline.stats['photos_imported']} photo(s)")
            if pipeline.stats.get("subtitles_imported", 0) > 0:
                success_msg.append(f"{pipeline.stats['subtitles_imported']} subtitle(s)")
            if pipeline.stats.get("audio_imported", 0) > 0:
                success_msg.append(f"{pipeline.stats['audio_imported']} audio track(s)")

            self.stdout.write(
                self.style.SUCCESS(
                    f"\n✓ Successfully imported {', '.join(success_msg)}!\n"
                )
            )
        else:
            self.stdout.write(self.style.WARNING("\n⚠ No content was imported\n"))

        if pipeline.stats["failed"] > 0:
            raise CommandError(
                "media pipeline finished with "
                f"{pipeline.stats['failed']} failure(s); "
                "source files were kept for retry"
            )
