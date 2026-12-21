from django.conf import settings
from django.test import TestCase, override_settings

from .models import SiteConfig


class SiteConfigEndpointTests(TestCase):
    """Tests for the public GET /config/ endpoint."""

    def test_config_without_auth_returns_200_and_full_shape(self):
        response = self.client.get("/config/")
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(
            set(data.keys()),
            {"brand", "theme", "agent", "locales", "features", "cdn_base"},
        )
        self.assertEqual(
            set(data["brand"].keys()),
            {"name", "tagline", "logo_url", "icon_url"},
        )
        self.assertEqual(
            set(data["theme"].keys()), {"primary_color", "accent_color"}
        )
        self.assertEqual(set(data["agent"].keys()), {"name", "enabled"})
        self.assertEqual(set(data["locales"].keys()), {"default", "available"})

        # Empty SiteConfig falls back to settings/env defaults.
        self.assertEqual(data["brand"]["name"], settings.BRAND_NAME)
        self.assertEqual(data["brand"]["tagline"], settings.BRAND_TAGLINE)
        self.assertEqual(data["brand"]["logo_url"], settings.BRAND_LOGO_URL)
        self.assertEqual(data["brand"]["icon_url"], settings.BRAND_ICON_URL)
        self.assertEqual(data["theme"]["primary_color"], "")
        self.assertEqual(data["theme"]["accent_color"], "")
        self.assertEqual(data["agent"]["name"], settings.AGENT_NAME)
        self.assertEqual(data["locales"]["default"], "en")
        self.assertEqual(data["locales"]["available"], ["en", "pt-BR"])
        self.assertEqual(data["features"], {"photos": True})
        self.assertEqual(data["cdn_base"], settings.MEDIA_CDN_BASE)

    def test_site_config_overrides_are_reflected(self):
        config = SiteConfig.get_solo()
        config.brand_name = "Custom Brand"
        config.tagline = "Custom tagline"
        config.logo_url = "https://example.com/logo.png"
        config.icon_url = "https://example.com/icon.png"
        config.primary_color = "#112233"
        config.accent_color = "#445566"
        config.default_locale = "pt-BR"
        config.available_locales = ["pt-BR", "en", "es"]
        config.features = {"photos": False, "beta": True}
        config.save()

        data = self.client.get("/config/").json()
        self.assertEqual(data["brand"]["name"], "Custom Brand")
        self.assertEqual(data["brand"]["tagline"], "Custom tagline")
        self.assertEqual(data["brand"]["logo_url"], "https://example.com/logo.png")
        self.assertEqual(data["brand"]["icon_url"], "https://example.com/icon.png")
        self.assertEqual(data["theme"]["primary_color"], "#112233")
        self.assertEqual(data["theme"]["accent_color"], "#445566")
        self.assertEqual(data["locales"]["default"], "pt-BR")
        self.assertEqual(data["locales"]["available"], ["pt-BR", "en", "es"])
        self.assertEqual(data["features"], {"photos": False, "beta": True})

    @override_settings(AGENT_API_KEY="")
    def test_agent_disabled_without_api_key(self):
        data = self.client.get("/config/").json()
        self.assertFalse(data["agent"]["enabled"])

    @override_settings(AGENT_API_KEY="sk-test")
    def test_agent_enabled_with_api_key(self):
        data = self.client.get("/config/").json()
        self.assertTrue(data["agent"]["enabled"])

    def test_singleton_always_uses_pk_1(self):
        first = SiteConfig.get_solo()
        other = SiteConfig(brand_name="Another")
        other.save()
        self.assertEqual(other.pk, 1)
        self.assertEqual(SiteConfig.objects.count(), 1)
        self.assertEqual(first.pk, other.pk)
