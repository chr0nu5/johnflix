from rest_framework import permissions

from .visibility import is_visible


class CanAccessHiddenContent(permissions.BasePermission):
    """
    Object-level guard delegating to core.visibility.is_visible.

    Strict exclusive semantics per mode:
    - public mode  -> only fully-public objects (whole parental chain public)
    - hidden mode  -> only effectively-hidden objects (superuser + ?hidden=true);
      superusers in hidden mode do NOT see public objects.
    """

    def has_permission(self, request, view):
        # Everyone may issue requests; querysets are filtered elsewhere.
        return True

    def has_object_permission(self, request, view, obj):
        return is_visible(obj, request=request)
