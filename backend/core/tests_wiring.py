"""
Route wiring for the P1 surfaces (search v2, discovery, signals, browse).

These tests guard the contract the frontend codes against: the routes
resolve, they are authenticated, the payload keys exist, and /home/feed/
stayed backwards compatible while gaining the discovery keys.
"""

from django.contrib.auth.models import User
from django.urls import resolve, reverse
from rest_framework.test import APITestCase

from core.models import Content, Episode, Genre, Media, Movie, Season
from core.test_mixins import RedisCacheMockMixin


class WiringFixtureMixin(RedisCacheMockMixin):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            "wire-admin", password="pw", is_superuser=True, is_staff=True
        )
        cls.member = User.objects.create_user("wire-member", password="pw")

        cls.genre = Genre.objects.create(name="Drama", hidden=False)
        cls.movie = Movie.objects.create(title="Wiring Public", hidden=False)
        cls.movie.genre.add(cls.genre)
        cls.movie_hidden = Movie.objects.create(title="Wiring Hidden", hidden=True)

        cls.content = Content.objects.create(name="Wiring Shows", hidden=False)
        cls.media = Media.objects.create(
            content=cls.content, name="Wiring Series", hidden=False
        )
        cls.season = Season.objects.create(media=cls.media, number=1, hidden=False)
        cls.episode = Episode.objects.create(
            season=cls.season, number=1, title="Wiring Ep", hidden=False
        )


class RouteResolutionTests(WiringFixtureMixin, APITestCase):
    """Every new surface is reachable by name and by path."""

    def test_named_routes_resolve(self):
        cases = {
            "search_suggest": "/search/suggest/",
            "unified_search": "/search/",
            "discovery_coverage": "/discovery/coverage/",
            "discovery_explore": "/discovery/explore/",
            "discovery_surprise": "/discovery/surprise/",
            "discovery_hidden_gems": "/discovery/hidden-gems/",
            "signals_batch": "/signals/",
            "signals_impressions": "/signals/impressions/",
        }
        for name, path in cases.items():
            self.assertEqual(reverse(name), path, name)
            self.assertEqual(resolve(path).url_name, name, path)

    def test_browse_rail_route(self):
        path = reverse("browse_rail", kwargs={"rail_id": "hidden_gems"})
        self.assertEqual(path, "/browse/hidden_gems/")
        self.assertEqual(resolve(path).url_name, "browse_rail")

    def test_search_routes_point_at_v2(self):
        from core.search import search_suggest_view, search_view_v2

        self.assertIs(resolve("/search/").func, search_view_v2)
        self.assertIs(resolve("/search/suggest/").func, search_suggest_view)

    def test_suggest_is_matched_before_search_catch_all(self):
        self.assertEqual(resolve("/search/suggest/").url_name, "search_suggest")


class AuthenticationTests(WiringFixtureMixin, APITestCase):
    """Only /config/ is public; every new surface requires a token."""

    def test_anonymous_is_rejected(self):
        for path in (
            "/search/",
            "/search/suggest/?q=a",
            "/discovery/coverage/",
            "/discovery/explore/",
            "/discovery/surprise/",
            "/discovery/hidden-gems/",
            "/browse/hidden_gems/",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)
        for path in ("/signals/", "/signals/impressions/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, {}, format="json").status_code, 401)

    def test_config_stays_public(self):
        self.assertEqual(self.client.get("/config/").status_code, 200)


class SearchContractTests(WiringFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.member)

    def test_search_keeps_legacy_envelope(self):
        response = self.client.get("/search/", {"search": "Wiring"})
        self.assertEqual(response.status_code, 200)
        for key in (
            "results",
            "count",
            "page",
            "page_size",
            "total_pages",
            "has_next",
            "has_previous",
            "next",
            "previous",
        ):
            self.assertIn(key, response.data, key)

    def test_search_hides_hidden_from_regular_user(self):
        response = self.client.get("/search/", {"search": "Wiring"})
        hashes = {item["hash"] for item in response.data["results"]}
        self.assertIn(self.movie.hash, hashes)
        self.assertNotIn(self.movie_hidden.hash, hashes)

    def test_regular_user_cannot_opt_into_hidden(self):
        response = self.client.get("/search/", {"search": "Wiring", "hidden": "true"})
        hashes = {item["hash"] for item in response.data["results"]}
        self.assertNotIn(self.movie_hidden.hash, hashes)

    def test_suggest_contract(self):
        response = self.client.get("/search/suggest/", {"q": "Wiring"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("suggestions", response.data)
        self.assertLessEqual(len(response.data["suggestions"]), 8)
        for item in response.data["suggestions"]:
            for key in ("type", "hash", "title", "url"):
                self.assertIn(key, item, key)


class DiscoveryContractTests(WiringFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.member)

    def test_coverage_shape(self):
        response = self.client.get("/discovery/coverage/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("overall", response.data)
        self.assertIn("libraries", response.data)
        self.assertIn("least_explored_genres", response.data)

    def test_explore_shape(self):
        response = self.client.get("/discovery/explore/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("deck", response.data)
        self.assertIsInstance(response.data["deck"], list)

    def test_surprise_shape(self):
        response = self.client.get("/discovery/surprise/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("pick", response.data)

    def test_hidden_gems_shape(self):
        response = self.client.get("/discovery/hidden-gems/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("results", response.data)

    def test_browse_known_rail_is_paginated(self):
        response = self.client.get("/browse/hidden_gems/")
        self.assertEqual(response.status_code, 200)
        for key in ("id", "title", "results", "count", "page", "total_pages"):
            self.assertIn(key, response.data, key)

    def test_browse_unknown_rail_is_404(self):
        response = self.client.get("/browse/not-a-rail/")
        self.assertEqual(response.status_code, 404)


class SignalsContractTests(WiringFixtureMixin, APITestCase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.member)

    def test_batch_accepts_new_types(self):
        response = self.client.post(
            "/signals/",
            {
                "signals": [
                    {"type": "deck_like", "hash": self.movie.hash},
                    {"type": "detail_view", "hash": self.episode.hash},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["accepted"], 2)
        self.assertEqual(response.data["rejected"], 0)

    def test_batch_rejects_hidden_for_regular_user(self):
        response = self.client.post(
            "/signals/",
            {"signals": [{"type": "deck_like", "hash": self.movie_hidden.hash}]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["accepted"], 0)
        self.assertEqual(response.data["rejected"], 1)

    def test_impressions_stored_count(self):
        response = self.client.post(
            "/signals/impressions/",
            {"hashes": [self.movie.hash], "surface": "explore"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("stored", response.data)


class HomeFeedAdditiveTests(WiringFixtureMixin, APITestCase):
    """The feed keeps every legacy key and gains the discovery ones."""

    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.member)

    def test_feed_keeps_legacy_shape(self):
        response = self.client.get("/home/feed/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["version"], "v3")
        self.assertIn("generated_at", response.data)
        self.assertIn("hero", response.data)
        for rail in (
            "recently_added",
            "continue_watching",
            "recommended",
            "playlists",
        ):
            self.assertIn(rail, response.data["rails"], rail)

    def test_feed_gains_discovery_keys(self):
        response = self.client.get("/home/feed/")
        self.assertIn("extra_rails", response.data)
        self.assertIsInstance(response.data["extra_rails"], list)
        self.assertIn("coverage", response.data)

    def test_extra_rails_expose_browse_contract(self):
        response = self.client.get("/home/feed/")
        for rail in response.data["extra_rails"]:
            for key in ("id", "title", "items"):
                self.assertIn(key, rail, key)

    def test_feed_survives_discovery_failure(self):
        from unittest.mock import patch

        with patch(
            "core.discovery.extra_rails", side_effect=RuntimeError("boom")
        ):
            response = self.client.get("/home/feed/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["extra_rails"], [])
        self.assertIsNone(response.data["coverage"])
        self.assertIn("recently_added", response.data["rails"])
