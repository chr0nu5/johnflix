"""
Single source of truth for public media URLs.

Every stored asset (video, cover, subtitle, audio track, photo) lives in an
S3-compatible bucket exposed through ``settings.MEDIA_CDN_BASE``. Nothing
outside this module may hardcode a bucket URL.
"""

from django.conf import settings


def media_url(path) -> str:
    """
    Build the absolute public URL for a stored media object.

    Accepts a FieldFile, a ``.url`` string (e.g. ``/tmp/abc.mp4``), a raw
    storage key or an already-absolute URL. Returns "" for empty values.
    """
    if not path:
        return ""
    value = str(path)
    if value.startswith("http://") or value.startswith("https://"):
        return value
    base = getattr(settings, "MEDIA_CDN_BASE", "")
    if not base:
        return value
    return f"{base}/{value.lstrip('/')}"
