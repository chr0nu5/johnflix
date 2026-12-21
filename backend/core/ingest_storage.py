"""Storage checks for inbox imports. All object keys are local to our bucket."""
import os
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from botocore.exceptions import ClientError
from django.utils.crypto import salted_hmac


def head(helper, key):
    info = helper.s3.head_object(Bucket=helper.bucket, Key=key)
    if info["ContentLength"] <= 0:
        raise ValueError("Empty storage object")
    return info


def _check_video(info, digest):
    metadata = info.get("Metadata", {})
    if metadata.get("source-sha256") != digest or metadata.get("video-bytes") != str(info["ContentLength"]):
        raise ValueError("Video fingerprint or length mismatch")


def publish_video(helper, path, digest):
    """Reuse the same object on a retry, even if the DB commit failed.

    The automatic worker serializes imports. An ambiguous HEAD must never
    trigger a new version in a versioned bucket. Only a 404 permits a PUT.
    """
    token = salted_hmac("johnflix.ingest.video", digest, algorithm="sha256").hexdigest()
    key = f"{token}.mp4"
    try:
        info = head(helper, key)
    except ClientError as exc:
        if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 404:
            raise
        size = os.path.getsize(path)
        if size <= 0:
            raise ValueError("Empty converted video")
        helper.s3.upload_file(
            path, helper.bucket, key,
            ExtraArgs={
                "ContentType": "video/mp4",
                "Metadata": {"source-sha256": digest, "video-bytes": str(size)},
            },
        )
        info = head(helper, key)
        if info["ContentLength"] != size:
            raise ValueError("Incomplete video upload")
    _check_video(info, digest)
    return key


def _playlist(helper, key):
    # Legacy JohnFLIX playlists contain absolute CDN URLs. Never fetch a
    # URL from the manifest, only look up the corresponding bucket key.
    obj = helper.s3.get_object(Bucket=helper.bucket, Key=key, Range="bytes=0-4194304")
    body = obj["Body"]
    try:
        text = body.read().decode("utf-8")
    finally:
        body.close()
    if not text.startswith("#EXTM3U") or len(text) >= 4194304:
        raise ValueError("Invalid or incomplete HLS playlist")
    entries = {PurePosixPath(urlsplit(line).path).name for line in text.splitlines() if line and not line.startswith("#")}
    if not entries:
        raise ValueError("Empty HLS playlist")
    return text, entries


def check_hls(helper, key):
    _, playlists = _playlist(helper, key)
    for playlist in playlists:
        text, segments = _playlist(helper, playlist)
        if "#EXT-X-ENDLIST" not in text or len(segments) != 1:
            raise ValueError("Incomplete legacy rendition")
        size = head(helper, segments.pop())["ContentLength"]
        ranges = re.findall(r"#EXT-X-BYTERANGE:(\d+)@(\d+)", text)
        if not ranges or max(int(n) + int(offset) for n, offset in ranges) > size:
            raise ValueError("Missing HLS video bytes")


def check_existing_video(helper, key, digest, catalog_digest):
    """A movie can have a legacy DB fingerprint. Episode numbers alone prove nothing."""
    if not digest or (catalog_digest and catalog_digest != digest):
        raise ValueError("Source mismatch")
    if key.lower().endswith(".m3u8"):
        if catalog_digest != digest:
            raise ValueError("Unverified legacy video")
        check_hls(helper, key)
    else:
        info = head(helper, key)
        if catalog_digest != digest or re.fullmatch(r"[0-9a-f]{64}\.mp4", key) or "source-sha256" in info.get("Metadata", {}):
            _check_video(info, digest)
