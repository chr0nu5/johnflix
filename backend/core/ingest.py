"""Stage inputs privately. Consume new files only after confirmed storage and DB commit."""
import hashlib
import inspect
import json
import os
import shutil
import tempfile
import time
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.db import transaction


def signature(path):
    stat = Path(path).stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ino]


def receipt_path(path):
    from .tasks import _pipeline_state_dir
    database = settings.DATABASES["default"]["NAME"]
    key = hashlib.sha256(f"{database}:{Path(path).absolute()}".encode()).hexdigest()
    return _pipeline_state_dir() / "completed" / (key + ".json")


def completed(path, *, strict=False):
    try:
        return json.loads(receipt_path(path).read_text()) == signature(path)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        # A damaged legacy receipt is not permission to delete an old file.
        if strict:
            raise
        return False


def _stable(path):
    """A ready file can dispatch a batch while its neighbours are still copying."""
    from .tasks import _load_scan_state
    stat = path.stat()
    scan = _load_scan_state(str(path))
    return (
        time.time() - stat.st_mtime >= int(os.getenv("MEDIA_PIPELINE_MIN_FILE_AGE_SECONDS", "45"))
        and scan.get("size") == stat.st_size and scan.get("mtime") == stat.st_mtime
        and scan.get("inode") == stat.st_ino
        and scan.get("stable_hits", 0) >= int(os.getenv("MEDIA_PIPELINE_STABLE_SCANS", "2"))
    )


def _snapshot(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_ctime_ns, stat.st_dev]


class InboxItem:
    """Evidence for one import. Never infer a successful upload from a skip count."""

    def __init__(self, pipeline, source, inbox, snapshots, pending):
        self.root = Path(pipeline.inbox).absolute()
        self.source = source
        self.inbox = inbox
        self.snapshots = snapshots
        self.pending = pending
        self.converted = {}
        self.uploads = {}
        self.digest = None
        self.video_key = None
        self.job = None
        self.remote_bytes = 0
        if source.suffix[1:].lower() in pipeline.SUPPORTED_VIDEO_EXTENSIONS:
            with (inbox / source.name).open("rb") as stream:
                self.digest = hashlib.file_digest(stream, "sha256").hexdigest()
            from .models import Intake
            self.job = Intake.objects.create(digest=self.digest, filename=source.name[:320], hidden="hidden" in source.parts,
                                             state="processing", byte_count=snapshots[source][0])

    def status(self, state, result=None):
        if self.job:
            self.job.state = state
            if result is not None:
                self.job.title_key = result.hash
                self.job.video_size = f"{int(result.width or 0)}×{int(result.height or 0)}"
                self.job.remote_bytes = self.remote_bytes
            self.job.save()

    def record(self, filepath, key, size):
        staged = self.converted.get(Path(filepath), Path(filepath))
        if staged.parent == self.inbox:
            self.uploads[self.source.parent / staged.name] = (key, size)

    def cleanup(self, pipeline, result):
        from .ingest_storage import check_existing_video, head
        from .models import Movie, Photo
        try:
            # Re-read the committed links, including any newly attached tracks.
            saved = type(result).objects.get(pk=result.pk)
            verified = set()
            if self.digest and self.source in self.pending:
                key = saved.media.name
                catalog_digest = saved.source_sha256 if isinstance(saved, Movie) else None
                if not key or (isinstance(saved, Movie) and catalog_digest != self.digest):
                    raise ValueError("Catalog fingerprint mismatch")
                if key != self.video_key:
                    check_existing_video(pipeline.helper, key, self.digest, catalog_digest)
                verified.add(self.source)

            if self.uploads:
                if isinstance(saved, Photo):
                    linked = {saved.photo.name}
                else:
                    linked = set(saved.audio_tracks.values_list("audio", flat=True))
                    if saved.subtitle_id:
                        linked.add(saved.subtitle.vtt.name)
                for path, (key, size) in self.uploads.items():
                    if path in self.pending and key in linked:
                        if head(pipeline.helper, key)["ContentLength"] != size:
                            raise ValueError("Attachment size mismatch")
                        verified.add(path)

            # Check *after* the network calls, including inode/ctime so a new
            # arrival at a previously used path cannot be mistaken for this copy.
            for path in verified:
                if not _inside(self.root, path) or _snapshot(path) != self.snapshots[path]:
                    raise ValueError("Inbox file changed")
            if not settings.MEDIA_CONSUME_INPUTS:
                from .tasks import _safe_write_json
                for path in self.snapshots:
                    if _snapshot(path) == self.snapshots[path]:
                        _safe_write_json(receipt_path(path), self.snapshots[path][:3])
                self.status("kept", saved)
                return
            for path in sorted(verified, key=lambda p: p == self.source):
                if _snapshot(path) != self.snapshots[path]:
                    raise ValueError("Inbox file changed")
                path.unlink()
                pipeline.stats["inputs_removed"] += 1
            self.status("imported" if self.video_key else "duplicate", saved)
        except Exception as exc:
            self.status("unconfirmed")
            pipeline.stats["failed"] += 1
            print(f"  Inbox cleanup deferred ({type(exc).__name__}). Source remains pending.")


def _inside(root, path):
    """Do not follow links outside the configured inbox, even through a parent."""
    return path.is_relative_to(root) and path.resolve() == root.resolve() / path.relative_to(root) and path.is_file()


def stage_import(process):
    """Run file operations on private copies, then finalize the original inputs."""
    parameters = inspect.signature(process)

    @wraps(process)
    def staged(pipeline, filepath, *args, **kwargs):
        if pipeline.verify:
            return process(pipeline, filepath, *args, **kwargs)
        from .tasks import _safe_write_json
        source = Path(filepath).absolute()
        files = [source]
        if source.suffix[1:].lower() in pipeline.SUPPORTED_VIDEO_EXTENSIONS:
            for extensions in (pipeline.SUPPORTED_AUDIO_EXTENSIONS, pipeline.SUPPORTED_SUBTITLE_EXTENSIONS):
                files.extend(map(Path, pipeline.find_sidecar_files(str(source), extensions)))
        consume = bool(pipeline.inbox and not pipeline.archive_dir)
        snapshots = {path: _snapshot(path) for path in files}
        pending = {path for path in files if not completed(path, strict=consume)}
        if not pipeline.reprocess and not pending:
            pipeline.stats["skipped"] += 1
            return None
        if consume:
            if not all(_inside(Path(pipeline.inbox).absolute(), path) for path in files):
                raise ValueError("Unsafe inbox path")
            if pipeline.stable_only and not all(_stable(path) for path in pending):
                pipeline.stats["skipped"] += 1
                return None
        before = pipeline.stats["failed"]
        skipped = pipeline.stats["skipped"]
        pipeline.upload_failed = False
        with tempfile.TemporaryDirectory(prefix="jf-ingest-", dir=pipeline.stage_dir) as directory:
            # The legacy metadata extractor checks the 'hidden' folder explicitly.
            inbox = Path(directory) / ("hidden" if "hidden" in source.parts else "inbox")
            inbox.mkdir()
            for path in files:
                shutil.copy2(path, inbox / path.name)
                if _snapshot(path) != snapshots[path]:
                    raise OSError("Input changed while staging. Retry when stable.")
            call = parameters.bind(pipeline, str(inbox / source.name), *args, **kwargs)
            if "working_dir" in parameters.parameters:
                call.arguments["working_dir"] = directory
            item = InboxItem(pipeline, source, inbox, snapshots, pending) if consume else None
            pipeline.item = item
            try:
                result = process(*call.args, **call.kwargs)
            except Exception:
                if item:
                    item.status("failed")
                raise
            finally:
                pipeline.item = None
        if pipeline.stats["failed"] != before or pipeline.upload_failed or result is None:
            if item:
                item.status("failed" if pipeline.stats["failed"] != before or pipeline.upload_failed else "skipped")
            return result
        if item:
            transaction.on_commit(lambda: item.cleanup(pipeline, result))
            return result
        duplicate = pipeline.stats["skipped"] > skipped
        for path, snapshot in snapshots.items():
            if _snapshot(path) != snapshot:
                continue
            _safe_write_json(receipt_path(path), snapshot[:3])
        if pipeline.archive_dir and not duplicate and _snapshot(source) == snapshots[source]:
            destination = Path(pipeline.archive_dir) / source.relative_to(pipeline.inbox)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                shutil.move(str(source), str(destination))
        return result
    return staged
