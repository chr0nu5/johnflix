"""
Backfill command: transcode existing progressive MP4 catalog items to
multi-quality HLS (fMP4 single-file renditions + master playlist).

For each target it downloads the current MP4 from storage, transcodes the
HLS ladder, uploads segments/playlists/master and points Movie.media or
Episode.media at the master playlist. The original MP4 is NEVER deleted
from storage, so the change is reversible.

This command is strictly manual. It must never be scheduled or wired into
Celery beat / autoscan.

Usage:
    python manage.py transcode_hls --hash <movie-or-episode-hash>
    python manage.py transcode_hls --all [--dry-run]
    python manage.py transcode_hls --all --renditions 1080,720
"""

import os
import uuid

import requests
from django.core.management.base import BaseCommand, CommandError

from core.management.commands.media_pipeline import (
    MediaPipeline,
    resolve_hls_renditions,
)
from core.models import Episode, Movie
from shared.helper import Helper
from shared.media import media_url

DOWNLOAD_CHUNK_SIZE = 1024 * 1024


class Command(BaseCommand):
    help = (
        "Transcode existing MP4 movies/episodes to multi-quality HLS. "
        "Keeps the original MP4 in storage (reversible). Manual use only - "
        "never schedule this command."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--hash",
            type=str,
            default=None,
            help="Hash of a single Movie or Episode to transcode",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Transcode every Movie and Episode whose media is an .mp4",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Only list what would be transcoded, change nothing",
        )
        parser.add_argument(
            "--renditions",
            type=str,
            default=None,
            help="Comma-separated ladder heights (default: HLS_RENDITIONS env, '1080,720,480')",
        )
        parser.add_argument(
            "--working-dir",
            type=str,
            default="/app/tmp",
            help="Working directory for temporary files",
        )

    def handle(self, *args, **options):
        target_hash = options["hash"]
        process_all = options["all"]
        dry_run = options["dry_run"]
        working_dir = options["working_dir"]
        renditions = resolve_hls_renditions(options["renditions"])

        if bool(target_hash) == bool(process_all):
            raise CommandError("Pass exactly one of --hash <hash> or --all")
        if not renditions:
            raise CommandError("No valid renditions configured")

        targets = self._collect_targets(target_hash, process_all)
        if not targets:
            self.stdout.write(self.style.WARNING("No MP4 targets found - nothing to do"))
            return

        ladder_label = ",".join(str(h) for h in renditions)
        self.stdout.write(
            f"🎞️  HLS backfill: {len(targets)} target(s), ladder {ladder_label}"
            f"{' [DRY-RUN]' if dry_run else ''}"
        )

        if dry_run:
            for i, (kind, obj) in enumerate(targets, 1):
                self.stdout.write(
                    f"  [{i}/{len(targets)}] [DRY-RUN] Would transcode {kind} "
                    f"'{self._label(obj)}' ({obj.hash}): {obj.media} → HLS master"
                )
            self.stdout.write(self.style.SUCCESS("Dry run complete - nothing changed"))
            return

        os.makedirs(working_dir, exist_ok=True)
        pipeline = MediaPipeline(
            helper=Helper(),
            skip_metadata=True,
            verify=False,
            output_mode="hls",
            hls_renditions=renditions,
        )

        done = 0
        failed = 0
        for i, (kind, obj) in enumerate(targets, 1):
            self.stdout.write(
                f"\n[{i}/{len(targets)}] {kind}: {self._label(obj)} ({obj.hash})"
            )
            try:
                master_name = self._transcode_target(pipeline, obj, working_dir)
            except KeyboardInterrupt:
                self.stdout.write(self.style.WARNING("\n⚠ Interrupted by user"))
                break
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"  ✗ Unexpected error: {e}"))
                failed += 1
                continue

            if master_name:
                type(obj).objects.filter(pk=obj.pk).update(media=master_name)
                done += 1
                self.stdout.write(
                    f"  ✓ media updated to {master_name} "
                    f"(old MP4 kept in storage: {obj.media})"
                )
            else:
                failed += 1

        self.stdout.write(
            f"\n📊 Done: {done} transcoded, {failed} failed, "
            f"{len(targets) - done - failed} not processed"
        )
        if failed:
            self.stdout.write(self.style.WARNING("⚠ Some targets failed - safe to re-run"))
        elif done:
            self.stdout.write(self.style.SUCCESS("✓ HLS backfill complete"))

    def _collect_targets(self, target_hash, process_all):
        """Return a list of ('movie'|'episode', obj) tuples to process."""
        if target_hash:
            obj = Movie.objects.filter(hash=target_hash).first()
            kind = "movie"
            if not obj:
                obj = Episode.objects.filter(hash=target_hash).first()
                kind = "episode"
            if not obj:
                raise CommandError(f"No Movie or Episode found with hash {target_hash}")

            media_name = str(obj.media or "")
            if not media_name.lower().endswith(".mp4"):
                raise CommandError(
                    f"{kind} '{self._label(obj)}' media is not an MP4 "
                    f"({media_name or 'empty'}) - nothing to transcode"
                )
            return [(kind, obj)]

        targets = []
        if process_all:
            movies = Movie.objects.filter(media__iendswith=".mp4").order_by("pk")
            episodes = Episode.objects.filter(media__iendswith=".mp4").order_by("pk")
            targets.extend(("movie", movie) for movie in movies)
            targets.extend(("episode", episode) for episode in episodes)
            self.stdout.write(
                f"🔍 Found {movies.count()} movie(s) and {episodes.count()} "
                "episode(s) with MP4 media"
            )
        return targets

    def _transcode_target(self, pipeline, obj, working_dir):
        """Download the MP4, transcode the HLS ladder, upload, return master name."""
        source_url = media_url(obj.media)
        if not source_url:
            self.stdout.write("  ✗ Could not resolve media URL")
            return None

        local_path = os.path.join(working_dir, f"transcode_{uuid.uuid4().hex}.mp4")
        self.stdout.write(f"  ⬇️  Downloading {source_url}")
        try:
            with requests.get(source_url, stream=True, timeout=60) as response:
                response.raise_for_status()
                with open(local_path, "wb") as out_file:
                    for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                        if chunk:
                            out_file.write(chunk)
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"  ✗ Download failed: {e}"))
            self._remove_quiet(local_path)
            return None

        try:
            master = pipeline.transcode_and_upload_hls(local_path, working_dir)
            if master and not obj.storyboard:
                sheet = pipeline.upload_storyboard(local_path, obj.duration)
                if sheet:
                    type(obj).objects.filter(pk=obj.pk, storyboard=obj.storyboard).update(storyboard=sheet)
            return master
        finally:
            self._remove_quiet(local_path)

    @staticmethod
    def _label(obj):
        return getattr(obj, "title", None) or str(obj)

    @staticmethod
    def _remove_quiet(path):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
