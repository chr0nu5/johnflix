"""
Single enforcement path for hidden-mode visibility.

Hidden mode is a privacy feature: hidden objects must be invisible to
regular users everywhere, and superusers browsing in hidden mode see ONLY
hidden objects (exclusive semantics). Any regression here is an incident.

Definitions
-----------
- ``hidden_mode``: True only for an authenticated superuser that sent
  ``?hidden=true`` (or a truthy variant) on the request.
- An object is **effectively hidden** when its own ``hidden`` flag is set
  OR any ancestor in its parental chain is hidden
  (Episode -> Season -> Media -> Content).
- Read visibility is exclusive per mode:
    * public mode  -> only objects whose whole chain is public
    * hidden mode  -> only effectively-hidden objects
- Write references (saving progress, adding to playlists) ignore the mode:
  regular users may only reference fully-public objects; superusers may
  reference anything.

Usage
-----
    qs = filter_visible(Episode.objects.all(), request)
    movie = get_visible_or_404(Movie, request, hash=hash)
    assert_can_reference(movie, request.user)   # write paths
"""

from django.db.models import Q
from django.http import Http404

TRUTHY = {"true", "1", "yes", "on"}

# Parental chain (relation paths from the model to each ancestor).
PARENT_CHAINS = {
    "Episode": ["season", "season__media", "season__media__content"],
    "Season": ["media", "media__content"],
    "Media": ["content"],
}


def resolve_hidden_mode(request) -> bool:
    """True only for superusers explicitly asking for the hidden library."""
    if request is None:
        return False
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_superuser", False):
        return False
    raw = request.query_params.get("hidden") if hasattr(request, "query_params") else None
    if raw is None:
        raw = request.GET.get("hidden") if hasattr(request, "GET") else None
    if raw is None:
        data = getattr(request, "data", None)
        if isinstance(data, dict):
            raw = data.get("hidden")
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() in TRUTHY if raw is not None else False


def _chain_paths(model) -> list:
    return PARENT_CHAINS.get(model.__name__, [])


def effective_hidden_q(model) -> Q:
    """Q matching effectively-hidden rows (own flag OR any ancestor's)."""
    q = Q(hidden=True)
    for path in _chain_paths(model):
        q |= Q(**{f"{path}__hidden": True})
    return q


def visibility_q(model, hidden_mode: bool) -> Q:
    """Q enforcing exclusive visibility for the given mode."""
    if hidden_mode:
        return effective_hidden_q(model)
    q = Q(hidden=False)
    for path in _chain_paths(model):
        q &= Q(**{f"{path}__hidden": False})
    return q


def filter_visible(queryset, request=None, hidden_mode=None):
    """Filter a queryset down to what the requester may see."""
    if hidden_mode is None:
        hidden_mode = resolve_hidden_mode(request)
    return queryset.filter(visibility_q(queryset.model, hidden_mode))


def _ancestors(obj):
    name = type(obj).__name__
    if name == "Episode":
        season = getattr(obj, "season", None)
        media = getattr(season, "media", None) if season else None
        content = getattr(media, "content", None) if media else None
        return [a for a in (season, media, content) if a is not None]
    if name == "Season":
        media = getattr(obj, "media", None)
        content = getattr(media, "content", None) if media else None
        return [a for a in (media, content) if a is not None]
    if name == "Media":
        content = getattr(obj, "content", None)
        return [content] if content is not None else []
    return []


def is_effectively_hidden(obj) -> bool:
    if getattr(obj, "hidden", False):
        return True
    return any(getattr(a, "hidden", False) for a in _ancestors(obj))


def is_visible(obj, request=None, hidden_mode=None) -> bool:
    """Exclusive per-mode visibility check for a single object."""
    if hidden_mode is None:
        hidden_mode = resolve_hidden_mode(request)
    return is_effectively_hidden(obj) is hidden_mode


def get_visible_or_404(model_or_queryset, request, hidden_mode=None, **lookup):
    """
    Fetch a single object enforcing visibility; raise Http404 both when it
    does not exist and when the requester may not see it (identical errors,
    so hidden objects do not leak their existence).
    """
    queryset = getattr(model_or_queryset, "objects", model_or_queryset)
    if hasattr(queryset, "all"):
        queryset = queryset.all()
    try:
        obj = queryset.get(**lookup)
    except queryset.model.DoesNotExist:
        raise Http404
    if not is_visible(obj, request=request, hidden_mode=hidden_mode):
        raise Http404
    return obj


def can_reference(obj, user) -> bool:
    """
    Write-path rule (progress saves, playlist membership, subtitle jobs):
    superusers may reference anything; everyone else only fully-public
    objects. Mode-independent on purpose - POSTs carry no hidden param.
    """
    if getattr(user, "is_superuser", False):
        return True
    return not is_effectively_hidden(obj)


def assert_can_reference(obj, user):
    """Raise Http404 (never 403 - existence must not leak) on violation."""
    if not can_reference(obj, user):
        raise Http404
