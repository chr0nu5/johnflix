"""
Media Cleanup Command
Manages and cleans up media processing directories.

Usage:
    python manage.py media_cleanup --help
    python manage.py media_cleanup --status
    python manage.py media_cleanup --clean-tmp
    python manage.py media_cleanup --clean-all
"""

import glob
import os

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Clean up media processing directories and show storage status"

    def add_arguments(self, parser):
        parser.add_argument(
            "--status", action="store_true", help="Show status of media directories"
        )
        parser.add_argument(
            "--clean-tmp", action="store_true", help="Clean temporary files in /app/tmp"
        )
        parser.add_argument(
            "--clean-convert",
            action="store_true",
            help="Clean all files in /app/convert (CAUTION!)",
        )
        parser.add_argument(
            "--clean-all",
            action="store_true",
            help="Clean both tmp and convert directories (CAUTION!)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be deleted without actually deleting",
        )

    def get_dir_size(self, path):
        """Calculate total size of directory in bytes"""
        total = 0
        try:
            for entry in os.scandir(path):
                if entry.is_file():
                    total += entry.stat().st_size
                elif entry.is_dir():
                    total += self.get_dir_size(entry.path)
        except Exception:
            pass
        return total

    def format_size(self, bytes):
        """Format bytes to human readable format"""
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if bytes < 1024.0:
                return f"{bytes:.2f} {unit}"
            bytes /= 1024.0
        return f"{bytes:.2f} PB"

    def count_files(self, path, extensions=None):
        """Count files in directory, optionally filtering by extension"""
        if not os.path.exists(path):
            return 0

        count = 0
        try:
            for entry in os.scandir(path):
                if entry.is_file():
                    if extensions is None:
                        count += 1
                    else:
                        if any(entry.name.lower().endswith(ext) for ext in extensions):
                            count += 1
        except Exception:
            pass
        return count

    def show_status(self):
        """Show status of media directories"""
        self.stdout.write(self.style.SUCCESS("\n" + "=" * 80))
        self.stdout.write(self.style.SUCCESS("📊 MEDIA DIRECTORIES STATUS"))
        self.stdout.write(self.style.SUCCESS("=" * 80))

        directories = {
            "/app/convert": {
                "description": "Input directory (videos to process)",
                "video_extensions": [".mp4", ".m4v", ".mkv", ".avi", ".mov", ".webm"],
                "subtitle_extensions": [".srt", ".vtt"],
            },
            "/app/tmp": {
                "description": "Temporary working directory",
                "video_extensions": [".mp4", ".m4v", ".mkv", ".avi", ".mov", ".webm"],
                "subtitle_extensions": [".srt", ".vtt"],
            },
        }

        for path, info in directories.items():
            self.stdout.write(f"\n📁 {path}")
            self.stdout.write(f"   {info['description']}")

            if not os.path.exists(path):
                self.stdout.write(self.style.WARNING("   ⚠ Directory does not exist"))
                continue

            # Total size
            size = self.get_dir_size(path)
            self.stdout.write(f"   💾 Size: {self.format_size(size)}")

            # Video files
            video_count = self.count_files(path, info["video_extensions"])
            self.stdout.write(f"   🎬 Video files: {video_count}")

            # Subtitle files
            subtitle_count = self.count_files(path, info["subtitle_extensions"])
            self.stdout.write(f"   📝 Subtitle files: {subtitle_count}")

            # Other files
            total_files = self.count_files(path)
            other_files = total_files - video_count - subtitle_count
            if other_files > 0:
                self.stdout.write(f"   📄 Other files: {other_files}")

            # List video files if not too many
            if video_count > 0 and video_count <= 10:
                self.stdout.write("   Files:")
                for ext in info["video_extensions"]:
                    files = glob.glob(f"{path}/*{ext}")
                    for file in files:
                        basename = os.path.basename(file)
                        file_size = os.path.getsize(file)
                        self.stdout.write(
                            f"      • {basename} ({self.format_size(file_size)})"
                        )

        self.stdout.write("\n")

    def clean_directory(self, path, description, dry_run=False):
        """Clean all files in a directory"""
        if not os.path.exists(path):
            self.stdout.write(self.style.WARNING(f"⚠ Directory does not exist: {path}"))
            return 0

        files = []
        for entry in os.scandir(path):
            if entry.is_file():
                files.append(entry.path)

        if not files:
            self.stdout.write(self.style.SUCCESS(f"✓ {description} is already empty"))
            return 0

        total_size = sum(os.path.getsize(f) for f in files)

        if dry_run:
            self.stdout.write(
                self.style.WARNING(f"\n🔍 DRY RUN - Would delete from {description}:")
            )
            for file in files:
                basename = os.path.basename(file)
                size = os.path.getsize(file)
                self.stdout.write(f"   • {basename} ({self.format_size(size)})")
            self.stdout.write(
                f"\n   Total: {len(files)} files, {self.format_size(total_size)}"
            )
            return len(files)

        # Confirm deletion if not dry run
        self.stdout.write(
            self.style.WARNING(
                f"\n⚠ About to delete {len(files)} files ({self.format_size(total_size)}) from {path}"
            )
        )
        self.stdout.write(self.style.WARNING("This action cannot be undone!"))

        confirm = input("\nType 'yes' to confirm deletion: ")
        if confirm.lower() != "yes":
            self.stdout.write(self.style.WARNING("✗ Deletion cancelled"))
            return 0

        # Delete files
        deleted = 0
        for file in files:
            try:
                os.remove(file)
                deleted += 1
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"✗ Failed to delete {file}: {e}"))

        self.stdout.write(
            self.style.SUCCESS(
                f"✓ Deleted {deleted} files ({self.format_size(total_size)}) from {description}"
            )
        )
        return deleted

    def handle(self, *args, **options):
        status = options["status"]
        clean_tmp = options["clean_tmp"]
        clean_convert = options["clean_convert"]
        clean_all = options["clean_all"]
        dry_run = options["dry_run"]

        # If no action specified, show status
        if not (status or clean_tmp or clean_convert or clean_all):
            self.show_status()
            return

        # Show status if requested
        if status:
            self.show_status()

        # Clean temporary directory
        if clean_tmp or clean_all:
            self.clean_directory("/app/tmp", "temporary directory", dry_run)

        # Clean convert directory
        if clean_convert or clean_all:
            self.clean_directory("/app/convert", "convert directory", dry_run)

        # Show status after cleaning
        if (clean_tmp or clean_convert or clean_all) and not dry_run:
            self.stdout.write("\n")
            self.show_status()
