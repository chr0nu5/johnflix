import re
from typing import Any, Dict, List, Optional, Tuple

import requests

from core.models import Episode, Movie, Subtitle
from shared.media import media_url

LANGUAGE_CODE_RE = re.compile(r"^[a-z]{2}$")
TIMESTAMP_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})[.,](\d{3})")
DEFAULT_SUBTITLE_LANGUAGE = "pt"
SUBTITLE_FETCH_TIMEOUT_SECONDS = 15


def validate_subtitle_language(language: Optional[str]) -> str:
    candidate = (language or DEFAULT_SUBTITLE_LANGUAGE).strip().lower()
    if not LANGUAGE_CODE_RE.match(candidate):
        raise ValueError("language must be ISO-639-1 (2 letters), e.g. 'pt' or 'en'")
    return candidate


def resolve_ai_subtitle_target(content_type: str, content_hash: str):
    normalized_type = (content_type or "").strip().lower()
    if normalized_type == "movie":
        return Movie.objects.get(hash=content_hash)
    if normalized_type == "episode":
        return Episode.objects.get(hash=content_hash)
    raise ValueError("content_type must be 'movie' or 'episode'")


def resolve_target_media_url(target) -> str:
    if not getattr(target, "media", None):
        raise ValueError("content media file not found")
    return media_url(target.media.url)


def resolve_target_duration(target) -> float:
    return float(getattr(target, "duration", 0) or 0)


def resolve_subtitle_for_language(target, language: str) -> Optional[Subtitle]:
    subtitle = getattr(target, "subtitle", None)
    if not subtitle:
        return None
    if (subtitle.language or "").strip().lower() != language:
        return None
    if not subtitle.vtt:
        return None
    return subtitle


def resolve_subtitle_url(subtitle: Subtitle) -> Optional[str]:
    if not subtitle or not subtitle.vtt:
        return None
    raw_url = subtitle.vtt.url or ""
    if not raw_url:
        return None
    if raw_url.startswith("http://") or raw_url.startswith("https://"):
        return raw_url
    return media_url(raw_url)


def fetch_subtitle_text(subtitle: Subtitle) -> str:
    subtitle_url = resolve_subtitle_url(subtitle)
    if not subtitle_url:
        raise ValueError("subtitle URL not available")
    response = requests.get(subtitle_url, timeout=SUBTITLE_FETCH_TIMEOUT_SECONDS)
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    return response.text


def _parse_time_token(token: str) -> Optional[float]:
    match = TIMESTAMP_RE.match((token or "").strip())
    if not match:
        return None
    hours, minutes, seconds, milliseconds = match.groups()
    return (
        int(hours) * 3600
        + int(minutes) * 60
        + int(seconds)
        + (int(milliseconds) / 1000.0)
    )


def parse_subtitle_text_to_cues(subtitle_text: str) -> List[Dict[str, Any]]:
    cues: List[Dict[str, Any]] = []
    if not subtitle_text:
        return cues

    lines = subtitle_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    idx = 0
    total_lines = len(lines)

    while idx < total_lines:
        line = (lines[idx] or "").strip()

        if (
            not line
            or line.upper() == "WEBVTT"
            or line.startswith("NOTE")
            or line.startswith("STYLE")
            or line.startswith("REGION")
        ):
            idx += 1
            continue

        # Optional numeric cue id (common in SRT)
        if line.isdigit() and idx + 1 < total_lines and "-->" in (lines[idx + 1] or ""):
            idx += 1
            line = (lines[idx] or "").strip()

        if "-->" not in line:
            idx += 1
            continue

        start_raw, end_raw = [part.strip() for part in line.split("-->", 1)]
        # Remove VTT settings after the end timestamp.
        end_token = end_raw.split(" ", 1)[0].strip()
        start_value = _parse_time_token(start_raw)
        end_value = _parse_time_token(end_token)

        idx += 1
        text_lines: List[str] = []
        while idx < total_lines and (lines[idx] or "").strip():
            text_lines.append(lines[idx].strip())
            idx += 1

        if (
            start_value is None
            or end_value is None
            or end_value <= start_value
            or not text_lines
        ):
            continue

        text = " ".join(part for part in text_lines if part).strip()
        if not text:
            continue

        cues.append({"start": start_value, "end": end_value, "text": text})
        idx += 1

    cues.sort(key=lambda cue: (cue.get("start", 0), cue.get("end", 0)))
    return cues


def build_track_payload_from_existing_subtitle(
    subtitle: Subtitle,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    subtitle_text = fetch_subtitle_text(subtitle)
    cues = parse_subtitle_text_to_cues(subtitle_text)
    return cues, resolve_subtitle_url(subtitle)
