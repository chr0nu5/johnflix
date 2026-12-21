"""Attach seek thumbnails to an existing title from a local copy of its video."""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from core.models import Episode, Movie
from core.storyboards import create_storyboard
from shared.helper import Helper


class Command(BaseCommand):
    help = "Generate a missing seek sheet from the corresponding local video. Never replaces media or existing sheets."

    def add_arguments(self, parser):
        parser.add_argument("--hash", required=True)
        parser.add_argument("--source", type=Path, required=True)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        key = options["hash"]
        target = Movie.objects.filter(hash=key).first() or Episode.objects.filter(hash=key).first()
        if not target or not target.media or target.duration <= 0:
            raise CommandError("An existing playable movie or episode with a known duration is required.")
        if target.storyboard:
            self.stdout.write("Already present, skipping.")
            return
        source = options["source"].resolve()
        if not source.is_file():
            raise CommandError("Source file not found.")
        if options["dry_run"]:
            self.stdout.write(f"Would create 20 thumbnails for {key} from {source.name}.")
            return
        path = create_storyboard(source, target.duration, Helper().upload_file)
        if not path:
            raise CommandError("Upload failed. The database was not changed.")
        updated = type(target).objects.filter(
            Q(storyboard__isnull=True) | Q(storyboard=""), pk=target.pk, media=target.media.name
        ).update(storyboard=path)
        if not updated:
            raise CommandError(f"Concurrent change, sheet left unattached: {path}")
        self.stdout.write(self.style.SUCCESS(f"Attached {path} to {key}."))
