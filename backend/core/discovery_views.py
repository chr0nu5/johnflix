"""
Discovery endpoints (P1 contract): coverage, explore deck, surprise pick,
hidden gems and paginated browse rails.

All endpoints are IsAuthenticated and respect hidden mode exclusively via
``core.visibility.resolve_hidden_mode`` (regular users can never opt into
hidden content). Responses are cached per user through shared.cache:
coverage for 15 minutes, everything else for 5 minutes keyed by
(user, date, hidden[, params]) so the daily rotation stays consistent.

URL wiring lives in core/urls.py (separate wave).
"""

from math import ceil

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from shared import cache as shared_cache

from . import discovery
from .visibility import resolve_hidden_mode

COVERAGE_RESOURCE = "discovery:coverage:v1"
EXPLORE_RESOURCE = "discovery:explore:v1"
SURPRISE_RESOURCE = "discovery:surprise:v1"
GEMS_RESOURCE = "discovery:gems:v1"
BROWSE_RESOURCE = "discovery:browse:v1"
COLLECTIONS_RESOURCE = "discovery:collections:v1"

TTL_COVERAGE = 60 * 15
TTL_DISCOVERY = 60 * 5


def _int_param(request, name, default, minimum, maximum):
    raw = request.query_params.get(name)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def _cached_user_payload(user_id, resource, params, ttl, builder):
    cache = shared_cache.redis_cache
    params = {**params, "revision": cache.get("catalog:revision") or 0}
    cached_value = cache.get_user(user_id, resource, params)
    if cached_value is not None:
        return cached_value
    payload = builder()
    cache.set_user(user_id, resource, payload, params, ttl)
    return payload


@extend_schema(
    tags=["Discovery"],
    description="Exploration meter per library plus least explored genres.",
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def discovery_coverage_view(request):
    hidden_mode = resolve_hidden_mode(request)
    payload = _cached_user_payload(
        request.user.id,
        COVERAGE_RESOURCE,
        {"hidden": hidden_mode},
        TTL_COVERAGE,
        lambda: discovery.coverage(request.user, hidden_mode=hidden_mode),
    )
    return Response(payload)


@extend_schema(
    tags=["Discovery"],
    description=(
        "Swipe deck of unseen titles, stratified by genre+decade, "
        "excluding items impressed in the last 7 days."
    ),
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def discovery_explore_view(request):
    hidden_mode = resolve_hidden_mode(request)
    limit = _int_param(request, "limit", 20, 1, 50)
    today = timezone.localdate()
    payload = _cached_user_payload(
        request.user.id,
        EXPLORE_RESOURCE,
        {"hidden": hidden_mode, "date": today.isoformat(), "limit": limit},
        TTL_DISCOVERY,
        lambda: {
            "deck": discovery.explore_deck(
                request.user, hidden_mode=hidden_mode, limit=limit, today=today
            )
        },
    )
    return Response(payload)


@extend_schema(
    tags=["Discovery"],
    description="One deterministic-per-day surprise pick with a reason.",
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def discovery_surprise_view(request):
    hidden_mode = resolve_hidden_mode(request)
    today = timezone.localdate()
    payload = _cached_user_payload(
        request.user.id,
        SURPRISE_RESOURCE,
        {"hidden": hidden_mode, "date": today.isoformat()},
        TTL_DISCOVERY,
        lambda: (
            discovery.surprise_pick(
                request.user, hidden_mode=hidden_mode, today=today
            )
            or {"pick": None, "reason": None, "reason_tag": None}
        ),
    )
    return Response(payload)


@extend_schema(
    tags=["Discovery"],
    description="Highly rated, rarely watched titles the user never opened.",
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def discovery_hidden_gems_view(request):
    hidden_mode = resolve_hidden_mode(request)
    limit = _int_param(request, "limit", 12, 1, 50)
    today = timezone.localdate()
    payload = _cached_user_payload(
        request.user.id,
        GEMS_RESOURCE,
        {"hidden": hidden_mode, "date": today.isoformat(), "limit": limit},
        TTL_DISCOVERY,
        lambda: {
            "results": discovery.hidden_gems(
                request.user, hidden_mode=hidden_mode, limit=limit
            )
        },
    )
    return Response(payload)


@extend_schema(
    tags=["Discovery"],
    description="All current dynamic franchise and public-playlist collections.",
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def discovery_collections_view(request):
    hidden_mode = resolve_hidden_mode(request)

    def build_payload():
        return {"results": discovery.collection_shelves(request.user, hidden_mode)}

    payload = _cached_user_payload(
        request.user.id,
        COLLECTIONS_RESOURCE,
        {"hidden": hidden_mode},
        TTL_DISCOVERY,
        build_payload,
    )
    return Response(payload)


@extend_schema(
    tags=["Discovery"],
    description=(
        "Paginated full version of any extra home rail "
        "(hidden_gems, vault, genre_roulette, collection:<key>)."
    ),
)
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def browse_rail_view(request, rail_id):
    hidden_mode = resolve_hidden_mode(request)
    page = _int_param(request, "page", 1, 1, 10000)
    page_size = _int_param(request, "page_size", 20, 1, 100)
    today = timezone.localdate()

    payload = _cached_user_payload(
        request.user.id,
        BROWSE_RESOURCE,
        {
            "hidden": hidden_mode,
            "date": today.isoformat(),
            "rail": rail_id,
        },
        TTL_DISCOVERY,
        lambda: discovery.rail_payload(
            request.user, hidden_mode=hidden_mode, rail_id=rail_id, today=today
        ),
    )
    if not payload:
        return Response({"detail": "Unknown rail."}, status=404)

    items = payload["items"]

    # Optional re-sort of the curated rail. "rank" (default) keeps the
    # engine's order; everything else is a stable client-friendly sort.
    ORDERING_KEYS = {
        "title": "title",
        "-title": "title",
        "date": "date",
        "-date": "date",
        "rating": "tmdb_rating",
        "-rating": "tmdb_rating",
    }
    ordering = request.query_params.get("ordering", "")
    if ordering in ORDERING_KEYS:
        key = ORDERING_KEYS[ordering]
        reverse = ordering.startswith("-")

        def sort_key(item):
            value = item.get(key)
            missing = value is None or value == ""
            if isinstance(value, str):
                value = value.casefold()
            return (missing != reverse, value if not missing else "")

        items = sorted(items, key=sort_key, reverse=reverse)

    count = len(items)
    total_pages = ceil(count / page_size) if count else 0
    start = (page - 1) * page_size
    return Response(
        {
            "id": payload["id"],
            "title": payload["title"],
            "results": items[start:start + page_size],
            "count": count,
            "page": page,
            "total_pages": total_pages,
        }
    )
