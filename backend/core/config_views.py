from django.conf import settings
from agent.llm import agent_enabled
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import SiteConfig


@api_view(["GET"])
@permission_classes([AllowAny])
@authentication_classes([])
def site_config_view(request):
    """Public site configuration for frontend bootstrapping.

    SiteConfig values win when non-empty; otherwise settings/env
    defaults are used.
    """
    config = SiteConfig.get_solo()
    return Response(
        {
            "brand": {
                "name": config.brand_name or settings.BRAND_NAME,
                "tagline": config.tagline or settings.BRAND_TAGLINE,
                "logo_url": config.logo_url or settings.BRAND_LOGO_URL,
                "icon_url": config.icon_url or settings.BRAND_ICON_URL,
            },
            "theme": {
                "primary_color": config.primary_color,
                "accent_color": config.accent_color,
            },
            "agent": {
                "name": settings.AGENT_NAME,
                "enabled": agent_enabled(),
            },
            "locales": {
                "default": config.default_locale or "en",
                "available": config.available_locales or ["en", "pt-BR"],
            },
            "features": {**{"photos": True}, **config.features},
            "cdn_base": settings.MEDIA_CDN_BASE,
        }
    )
