"""Index existing subtitles. No transcription, media mutations or third-party AI."""

import math
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from core.models import Dialogue, Episode, Movie
from core.subtitle_ai import parse_subtitle_text_to_cues
from core.visibility import filter_visible
from shared.media import media_url


def read_cues(track):
    url = media_url(track.vtt.url)
    root = urlsplit(settings.MEDIA_CDN_BASE)
    parsed = urlsplit(url)
    if root.scheme != "https" or parsed.netloc != root.netloc or parsed.scheme != "https":
        raise ValueError("Only the configured HTTPS media origin is allowed")
    if not parsed.path.startswith(root.path.rstrip("/") + "/") or ".." in parsed.path:
        raise ValueError("Unexpected path")
    with requests.get(url, stream=True, timeout=(4, 12), allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError("Unavailable subtitle")
        content = bytearray()
        for chunk in response.iter_content(16384):
            content.extend(chunk)
            if len(content) > 4_194_304:
                raise ValueError("Subtitle too large")
    return parse_subtitle_text_to_cues(content.decode("utf-8-sig", errors="replace"))


def rows(obj, kind, track, cues, key):
    offset = getattr(track, "time_offset", None) or 0
    for cue in cues[:25000]:
        start, end = float(cue["start"]) + offset, float(cue["end"]) + offset
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
            continue
        text = " ".join(str(cue["text"]).replace("\x00", "").split())[:900]
        if text:
            yield Dialogue(
                content_hash=obj.hash,
                kind=kind,
                language=track.language,
                track=key,
                start=start,
                end=end,
                text=text,
            )


class Command(BaseCommand):
    help = (
        "Build a local search index from completed public subtitles. --cdn also reads existing public VTTs."
    )

    def add_arguments(self, parser):
        parser.add_argument("--hash")
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--cdn", action="store_true")
        parser.add_argument("--refresh", action="store_true")

    def handle(self, *args, **opts):
        remaining = max(0, opts["limit"])
        done = skipped = count = 0
        for kind, model in (("movie", Movie), ("episode", Episode)):
            qs = filter_visible(model.objects.all(), hidden_mode=False)
            if opts["hash"]:
                qs = qs.filter(hash=opts["hash"])
            elif not opts["refresh"]:
                qs = qs.exclude(hash__in=Dialogue.objects.filter(kind=kind).values("content_hash"))
            cond = Q(ai_subtitle_tracks__status="completed")
            if opts["cdn"]:
                cond |= Q(subtitle__vtt__gt="")
            if not remaining:
                break
            for obj in qs.filter(cond).distinct().order_by("pk")[:remaining]:
                remaining -= 1
                lines = []
                try:
                    for track in obj.ai_subtitle_tracks.filter(status="completed"):
                        lines.extend(rows(obj, kind, track, track.cues, "ai:" + str(track.pk)))
                    if opts["cdn"] and obj.subtitle and obj.subtitle.vtt:
                        track = obj.subtitle
                        lines.extend(rows(obj, kind, track, read_cues(track), "vtt:" + str(track.pk)))
                except (ValueError, KeyError, TypeError, requests.RequestException):
                    skipped += 1
                    continue
                with transaction.atomic():
                    old = Dialogue.objects.filter(content_hash=obj.hash, kind=kind)
                    if not opts["cdn"]:
                        old = old.filter(track__startswith="ai:")
                    old.delete()
                    Dialogue.objects.bulk_create(lines, batch_size=500)
                done += 1
                count += len(lines)
        self.stdout.write(f"Indexed {count} lines from {done} titles. Skipped {skipped}.")
