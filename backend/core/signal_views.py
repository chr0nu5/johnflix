"""
Signal ingestion endpoints (P1 contract):

- POST /signals/             batch of interaction signals
- POST /signals/impressions/ daily impression sets for anti-repetition

Rules:
- signal types must be one of UserInteractionSignal.SIGNAL_CHOICES;
- hashes resolve to a Movie or an Episode; targets a regular user cannot
  reference (effectively hidden anywhere in the chain) are counted in
  "rejected" via core.visibility.can_reference — never a different error,
  so hidden objects do not leak their existence;
- 120s dedupe, mirroring core.views.track_interaction_signal: duplicates
  (in-batch or recent in DB) are acknowledged as accepted but not stored;
- accepted rows are created with a single bulk_create.
"""

from datetime import timedelta

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from shared import cache as shared_cache

from . import discovery
from .models import Episode, Movie, UserInteractionSignal
from .visibility import can_reference

ALLOWED_SIGNAL_TYPES = {
    choice[0] for choice in UserInteractionSignal.SIGNAL_CHOICES
}
DEDUPE_WINDOW_SECONDS = 120
MAX_BATCH_SIZE = 100
MAX_IMPRESSION_HASHES = 200

# Signals that change the user's "seen" sets and therefore the discovery
# surfaces cached per user.
SEEN_AFFECTING_TYPES = {"play_start", "watch_completed"}


def _resolve_target(hash_value):
    """Resolve a hash into (movie, episode); (None, None) when unknown."""
    movie = Movie.objects.filter(hash=hash_value).first()
    if movie is not None:
        return movie, None
    episode = (
        Episode.objects.select_related("season__media__content")
        .filter(hash=hash_value)
        .first()
    )
    if episode is not None:
        return None, episode
    return None, None


@extend_schema(
    tags=["Signals"],
    description=(
        "Batch interaction signals. Returns counts: accepted (valid, "
        "including 120s-deduped no-ops) and rejected (bad type, unknown "
        "hash or non-referenceable target)."
    ),
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def signals_batch_view(request):
    data = request.data if isinstance(request.data, dict) else {}
    signals = data.get("signals")
    if not isinstance(signals, list):
        return Response(
            {"detail": "signals must be a list."}, status=400
        )
    if len(signals) > MAX_BATCH_SIZE:
        return Response(
            {"detail": f"At most {MAX_BATCH_SIZE} signals per batch."},
            status=400,
        )

    user = request.user
    threshold = timezone.now() - timedelta(seconds=DEDUPE_WINDOW_SECONDS)
    accepted = 0
    rejected = 0
    batch_keys = set()
    to_create = []

    for entry in signals:
        if not isinstance(entry, dict):
            rejected += 1
            continue
        signal_type = entry.get("type")
        hash_value = entry.get("hash")
        if signal_type not in ALLOWED_SIGNAL_TYPES:
            rejected += 1
            continue
        if not isinstance(hash_value, str) or not hash_value.strip():
            rejected += 1
            continue

        movie, episode = _resolve_target(hash_value.strip())
        target = movie or episode
        if target is None or not can_reference(target, user):
            rejected += 1
            continue

        accepted += 1

        dedupe_key = (signal_type, type(target).__name__, target.pk)
        if dedupe_key in batch_keys:
            continue
        duplicate_exists = UserInteractionSignal.objects.filter(
            user=user,
            signal_type=signal_type,
            movie=movie,
            episode=episode,
            created_date__gte=threshold,
        ).exists()
        if duplicate_exists:
            continue
        batch_keys.add(dedupe_key)

        try:
            signal_value = float(entry.get("value", 1.0))
        except (TypeError, ValueError):
            signal_value = 1.0
        metadata = entry.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}

        to_create.append(
            UserInteractionSignal(
                user=user,
                movie=movie,
                episode=episode,
                signal_type=signal_type,
                signal_value=signal_value,
                metadata=metadata,
            )
        )

    if to_create:
        UserInteractionSignal.objects.bulk_create(to_create)
        if any(s.signal_type in SEEN_AFFECTING_TYPES for s in to_create):
            # Seen-sets changed: drop the user's cached discovery surfaces
            # and personalized home rails.
            shared_cache.redis_cache.invalidate_user(user.id, "discovery")
            from core.views import invalidate_user_personalized_cache

            invalidate_user_personalized_cache(user.id)

    return Response({"accepted": accepted, "rejected": rejected})


@extend_schema(
    tags=["Signals"],
    description=(
        "Store impression hashes in the user's daily Redis set (TTL 8 "
        "days). Used by discovery surfaces for 7-day anti-repetition."
    ),
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def signals_impressions_view(request):
    data = request.data if isinstance(request.data, dict) else {}
    hashes = data.get("hashes")
    if not isinstance(hashes, list):
        return Response({"detail": "hashes must be a list."}, status=400)

    clean = [
        str(value).strip()[:64]
        for value in hashes
        if isinstance(value, str) and value.strip()
    ][:MAX_IMPRESSION_HASHES]

    stored = discovery.record_impressions(request.user, clean)
    if stored:
        from .discovery_views import EXPLORE_RESOURCE
        shared_cache.redis_cache.invalidate_user(request.user.id, EXPLORE_RESOURCE)
    return Response({"stored": stored})
