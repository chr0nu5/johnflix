"""
Tests for the discovery engine (core/discovery.py), its endpoints
(core/discovery_views.py) and the signal ingestion endpoints
(core/signal_views.py).

URLs for these views are wired in a separate wave, so views are exercised
directly through APIRequestFactory. Redis is mocked via CacheTestMixin
(shared.cache.redis_cache patched, enabled=False) except where a fake
in-memory Redis is injected on purpose.
"""

from datetime import date, timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from core import discovery
from core.discovery_views import (
    browse_rail_view,
    discovery_collections_view,
    discovery_coverage_view,
    discovery_explore_view,
    discovery_hidden_gems_view,
    discovery_surprise_view,
)
from core.models import (
    Content,
    Episode,
    Genre,
    Media,
    Movie,
    Playlist,
    Progress,
    Season,
    UserInteractionSignal,
    WatchList,
)
from core.signal_views import signals_batch_view, signals_impressions_view
from core.test_mixins import CacheTestMixin

DAY_ONE = date(2026, 7, 1)


class BaseCatalogMixin(CacheTestMixin):
    """Small catalog with known medians, genres, decades and a hidden slice."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("disco-user", password="x")
        cls.superuser = User.objects.create_user(
            "disco-admin", password="x", is_superuser=True
        )

        cls.genre_action = Genre.objects.create(name="Action", hidden=False)
        cls.genre_drama = Genre.objects.create(name="Drama", hidden=False)
        cls.genre_doc = Genre.objects.create(name="Documentary", hidden=False)

        def movie(title, genre, year, rating, views, hidden=False):
            obj = Movie.objects.create(
                title=title,
                date=date(year, 6, 1),
                tmdb_rating=rating,
                views=views,
                hidden=hidden,
                duration=5400,
            )
            obj.genre.add(genre)
            return obj

        # Visible views: 100, 90, 80, 5, 1 -> median 80.
        cls.seen_movie = movie("Seen Action", cls.genre_action, 2020, 7.5, 100)
        cls.signal_movie = movie("Signal Drama", cls.genre_drama, 2019, 8.0, 90)
        cls.unseen_action = movie(
            "Unseen Action", cls.genre_action, 2018, 6.0, 80
        )
        cls.unseen_drama = movie("Old Drama", cls.genre_drama, 1995, 7.8, 5)
        cls.unseen_doc = movie("Fresh Doc", cls.genre_doc, 2021, 8.5, 1)
        cls.hidden_movie = movie(
            "Hidden Movie", cls.genre_action, 2017, 9.0, 50, hidden=True
        )

        Progress.objects.create(user=cls.user, movie=cls.seen_movie, time=100)
        UserInteractionSignal.objects.create(
            user=cls.user, movie=cls.signal_movie, signal_type="play_start"
        )

        cls.content = Content.objects.create(name="TV Shows", hidden=False)
        cls.media = Media.objects.create(
            content=cls.content, name="Show", hidden=False
        )
        cls.season = Season.objects.create(
            media=cls.media, number=1, hidden=False
        )
        cls.ep_seen = Episode.objects.create(
            season=cls.season, number=1, title="E1", hidden=False
        )
        cls.ep_unseen = Episode.objects.create(
            season=cls.season, number=2, title="E2", hidden=False
        )
        Progress.objects.create(user=cls.user, episode=cls.ep_seen, time=60)

        cls.content_hidden = Content.objects.create(
            name="Hidden Shows", hidden=True
        )
        media_hidden = Media.objects.create(
            content=cls.content_hidden, name="Hidden Show", hidden=False
        )
        season_hidden = Season.objects.create(
            media=media_hidden, number=1, hidden=False
        )
        cls.ep_hidden_chain = Episode.objects.create(
            season=season_hidden, number=1, title="Hidden E1", hidden=False
        )

        cls.unseen_hashes = {
            cls.unseen_action.hash,
            cls.unseen_drama.hash,
            cls.unseen_doc.hash,
        }


class SeenSetTests(BaseCatalogMixin, TestCase):
    def test_seen_movie_ids_uses_progress_and_play_signals(self):
        seen = discovery.seen_movie_ids(self.user)
        self.assertEqual(seen, {self.seen_movie.id, self.signal_movie.id})

    def test_watch_progress_signal_does_not_mark_seen(self):
        UserInteractionSignal.objects.create(
            user=self.user, movie=self.unseen_doc, signal_type="watch_progress"
        )
        self.assertNotIn(
            self.unseen_doc.id, discovery.seen_movie_ids(self.user)
        )

    def test_seen_episode_ids(self):
        self.assertEqual(
            discovery.seen_episode_ids(self.user), {self.ep_seen.id}
        )


class CoverageTests(BaseCatalogMixin, TestCase):
    def test_coverage_math(self):
        payload = discovery.coverage(self.user, hidden_mode=False)

        movies_lib = payload["libraries"][0]
        self.assertEqual(movies_lib["key"], "movies")
        self.assertEqual(movies_lib["total"], 5)  # hidden movie excluded
        self.assertEqual(movies_lib["seen"], 2)
        self.assertEqual(movies_lib["pct"], 40.0)

        content_libs = {
            lib["key"]: lib for lib in payload["libraries"][1:]
        }
        self.assertIn(self.content.hash, content_libs)
        tv = content_libs[self.content.hash]
        self.assertEqual((tv["seen"], tv["total"], tv["pct"]), (1, 2, 50.0))
        # Hidden content library never shows up for a regular user.
        self.assertNotIn(self.content_hidden.hash, content_libs)

        self.assertEqual(payload["overall"]["seen"], 3)
        self.assertEqual(payload["overall"]["total"], 7)
        self.assertEqual(payload["overall"]["pct"], 42.9)

    def test_least_explored_genres_sorted_by_pct(self):
        payload = discovery.coverage(self.user, hidden_mode=False)
        genres = payload["least_explored_genres"]
        self.assertLessEqual(len(genres), 5)
        self.assertEqual(genres[0]["hash"], self.genre_doc.hash)
        self.assertEqual(genres[0]["pct"], 0.0)
        pcts = [row["pct"] for row in genres]
        self.assertEqual(pcts, sorted(pcts))


class ExploreDeckTests(BaseCatalogMixin, TestCase):
    def test_deck_contains_only_unseen_visible_movies(self):
        deck = discovery.explore_deck(self.user, limit=20, today=DAY_ONE)
        hashes = {item["hash"] for item in deck}
        self.assertEqual(hashes, self.unseen_hashes)
        self.assertNotIn(self.hidden_movie.hash, hashes)

    def test_deck_is_deterministic_within_a_day(self):
        first = discovery.explore_deck(self.user, limit=20, today=DAY_ONE)
        second = discovery.explore_deck(self.user, limit=20, today=DAY_ONE)
        self.assertEqual(
            [i["hash"] for i in first], [i["hash"] for i in second]
        )

    def test_deck_order_changes_across_days(self):
        base = [
            i["hash"]
            for i in discovery.explore_deck(self.user, limit=20, today=DAY_ONE)
        ]
        changed = False
        for offset in range(1, 40):
            other = [
                i["hash"]
                for i in discovery.explore_deck(
                    self.user, limit=20, today=DAY_ONE + timedelta(days=offset)
                )
            ]
            if other != base:
                changed = True
                break
        self.assertTrue(changed)

    def test_deck_round_robins_between_strata(self):
        # Three candidates in three distinct (genre, decade) strata: the
        # first three picks must come from three different genres.
        deck = discovery.explore_deck(self.user, limit=3, today=DAY_ONE)
        first_genres = {item["genre"][0]["hash"] for item in deck}
        self.assertEqual(len(first_genres), 3)

    def test_deck_items_have_reason_and_home_shape(self):
        deck = discovery.explore_deck(self.user, limit=5, today=DAY_ONE)
        for item in deck:
            self.assertIn("deck_reason", item)
            for key in ("hash", "title", "cover", "is_watchlist", "progress"):
                self.assertIn(key, item)

    def test_deck_excludes_impressed_hashes(self):
        with patch.object(
            discovery,
            "impressed_hashes",
            return_value={self.unseen_doc.hash},
        ):
            deck = discovery.explore_deck(self.user, limit=20, today=DAY_ONE)
        hashes = {item["hash"] for item in deck}
        self.assertNotIn(self.unseen_doc.hash, hashes)
        self.assertEqual(
            hashes, {self.unseen_action.hash, self.unseen_drama.hash}
        )


class SurpriseTests(BaseCatalogMixin, TestCase):
    CANDIDATES = property(
        lambda self: {self.unseen_drama.hash, self.unseen_doc.hash}
    )

    def test_pick_is_deterministic_within_a_day(self):
        first = discovery.surprise_pick(self.user, today=DAY_ONE)
        second = discovery.surprise_pick(self.user, today=DAY_ONE)
        self.assertEqual(first["pick"]["hash"], second["pick"]["hash"])
        self.assertIn(first["pick"]["hash"], self.CANDIDATES)

    def test_pick_changes_across_days(self):
        base = discovery.surprise_pick(self.user, today=DAY_ONE)["pick"]["hash"]
        changed = False
        for offset in range(1, 40):
            other = discovery.surprise_pick(
                self.user, today=DAY_ONE + timedelta(days=offset)
            )["pick"]["hash"]
            if other != base:
                changed = True
                break
        self.assertTrue(changed)

    def test_pick_never_low_rated_seen_or_hidden(self):
        for offset in range(15):
            result = discovery.surprise_pick(
                self.user, today=DAY_ONE + timedelta(days=offset)
            )
            self.assertIn(result["pick"]["hash"], self.CANDIDATES)
            self.assertIn(
                result["reason_tag"],
                {"hidden_gem", "vault", "genre_stretch", "crowd_pleaser"},
            )
            self.assertTrue(result["reason"])

    def test_no_candidates_returns_none(self):
        fresh = User.objects.create_user("fresh", password="x")
        Movie.objects.filter(tmdb_rating__gte=6.5).update(tmdb_rating=1.0)
        self.assertIsNone(discovery.surprise_pick(fresh, today=DAY_ONE))


class HiddenGemsTests(BaseCatalogMixin, TestCase):
    def test_gems_are_high_rated_below_median_and_unseen(self):
        gems = discovery.hidden_gems(self.user, limit=12)
        hashes = [item["hash"] for item in gems]
        # median views = 80; rating >= 7; unseen only.
        self.assertEqual(
            set(hashes), {self.unseen_drama.hash, self.unseen_doc.hash}
        )
        for item in gems:
            self.assertIn("Rated", item["reason"])
            self.assertEqual(item["reason_tag"], "hidden_gem")

    def test_gems_respect_limit(self):
        gems = discovery.hidden_gems(self.user, limit=1)
        self.assertEqual(len(gems), 1)


class HiddenGemsZeroMedianTests(CacheTestMixin, TestCase):
    """Catalogs where most titles were never opened must still yield gems."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("zero-median", password="x")
        cls.gem = Movie.objects.create(
            title="Untouched Gem", tmdb_rating=8.2, views=0
        )
        Movie.objects.create(title="Untouched Meh", tmdb_rating=5.0, views=0)
        Movie.objects.create(title="Watched Once", tmdb_rating=7.5, views=1)

    def test_zero_median_falls_back_to_never_watched(self):
        # median views == 0: strict < 0 would return nothing.
        gems = discovery.hidden_gems(self.user, limit=12)
        self.assertEqual([item["hash"] for item in gems], [self.gem.hash])


class VaultTests(BaseCatalogMixin, TestCase):
    def test_vault_returns_old_untouched_quality_titles(self):
        items = discovery.vault(self.user, limit=12, today=DAY_ONE)
        self.assertEqual(
            [item["hash"] for item in items], [self.unseen_drama.hash]
        )
        self.assertEqual(items[0]["reason_tag"], "vault")
        self.assertIn("1995", items[0]["reason"])

    def test_any_user_trace_excludes_from_vault(self):
        WatchList.objects.create(user=self.user, movie=self.unseen_drama)
        items = discovery.vault(self.user, limit=12, today=DAY_ONE)
        self.assertEqual(items, [])


class GenreRouletteTests(BaseCatalogMixin, TestCase):
    def test_roulette_is_deterministic_and_least_explored(self):
        first = discovery.genre_roulette(self.user, today=DAY_ONE)
        second = discovery.genre_roulette(self.user, today=DAY_ONE)
        self.assertEqual(first["genre"], second["genre"])
        self.assertIn(
            first["genre"]["hash"],
            {
                self.genre_action.hash,
                self.genre_drama.hash,
                self.genre_doc.hash,
            },
        )
        self.assertTrue(first["title"].startswith("Tonight: "))

    def test_roulette_items_are_unseen_and_from_genre(self):
        payload = discovery.genre_roulette(self.user, today=DAY_ONE)
        genre_hash = payload["genre"]["hash"]
        seen_hashes = {self.seen_movie.hash, self.signal_movie.hash}
        for item in payload["items"]:
            self.assertNotIn(item["hash"], seen_hashes)
            self.assertIn(
                genre_hash, {g["hash"] for g in item["genre"]}
            )

    def test_roulette_genre_changes_across_days(self):
        base = discovery.genre_roulette(self.user, today=DAY_ONE)
        changed = False
        for offset in range(1, 40):
            other = discovery.genre_roulette(
                self.user, today=DAY_ONE + timedelta(days=offset)
            )
            if other["genre"]["hash"] != base["genre"]["hash"]:
                changed = True
                break
        self.assertTrue(changed)


class CollectionsTests(CacheTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("collector", password="x")
        cls.alien_base = Movie.objects.create(
            title="Alien", date=date(1979, 5, 25)
        )
        cls.alien_covenant = Movie.objects.create(
            title="Alien: Covenant", date=date(2017, 5, 19)
        )
        cls.alien_res = Movie.objects.create(
            title="Alien: Resurrection", date=date(1997, 11, 26)
        )
        cls.alien_3 = Movie.objects.create(
            title="Alien 3", date=date(1992, 5, 22)
        )
        # Only two Rocky titles: below the >=3 threshold.
        Movie.objects.create(title="Rocky II", date=date(1979, 6, 15))
        Movie.objects.create(title="Rocky III", date=date(1982, 5, 28))
        cls.hidden_franchise = Movie.objects.create(
            title="Alien: Hidden Cut", hidden=True
        )

        cls.public_playlist = Playlist.objects.create(
            name="Staff Picks", user=None, hidden=False
        )
        cls.public_playlist.movies.add(cls.alien_base, cls.alien_3)
        private = Playlist.objects.create(
            name="My Private", user=cls.user, hidden=False
        )
        private.movies.add(cls.alien_base)

    def test_prefix_extraction(self):
        self.assertEqual(discovery._collection_prefix("Alien: Covenant"), "Alien")
        self.assertEqual(discovery._collection_prefix("Alien 3"), "Alien")
        self.assertEqual(discovery._collection_prefix("Rocky II"), "Rocky")
        self.assertEqual(
            discovery._collection_prefix("Mad Max - Fury Road"), "Mad Max"
        )
        self.assertIsNone(discovery._collection_prefix("Heat"))

    def test_clusters_require_three_movies_and_join_base_title(self):
        result = discovery.collections(hidden_mode=False)
        by_id = {entry["id"]: entry for entry in result}

        self.assertIn("collection:alien", by_id)
        alien_ids = set(by_id["collection:alien"]["movie_ids"])
        self.assertEqual(
            alien_ids,
            {
                cls.id
                for cls in (
                    self.alien_base,
                    self.alien_covenant,
                    self.alien_res,
                    self.alien_3,
                )
            },
        )
        # Hidden movie never leaks into public collections.
        self.assertNotIn(self.hidden_franchise.id, alien_ids)
        self.assertNotIn("collection:rocky", by_id)

    def test_public_playlists_become_collections_private_do_not(self):
        result = discovery.collections(hidden_mode=False)
        by_id = {entry["id"]: entry for entry in result}
        playlist_id = f"collection:pl-{self.public_playlist.hash}"
        self.assertIn(playlist_id, by_id)
        self.assertEqual(by_id[playlist_id]["title"], "Collection: Staff Picks")
        self.assertEqual(len(by_id), 2)  # alien cluster + public playlist

    def test_browse_collection_rail(self):
        factory = APIRequestFactory()
        request = factory.get("/browse/collection:alien/")
        force_authenticate(request, user=self.user)
        response = browse_rail_view(request, "collection:alien")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], "collection:alien")
        self.assertEqual(response.data["count"], 4)
        self.assertEqual(response.data["total_pages"], 1)

    def test_collections_endpoint_lists_inferred_collections(self):
        factory = APIRequestFactory()
        request = factory.get("/discovery/collections/")
        force_authenticate(request, user=self.user)

        response = discovery_collections_view(request)

        self.assertEqual(response.status_code, 200)
        by_id = {entry["id"]: entry for entry in response.data["results"]}
        self.assertIn("collection:alien", by_id)
        self.assertEqual(by_id["collection:alien"]["total"], 4)
        self.assertEqual(
            by_id["collection:alien"]["see_all"],
            "/browse/collection:alien",
        )


class ExtraRailsTests(BaseCatalogMixin, TestCase):
    def test_rails_shape_and_daily_determinism(self):
        rails = discovery.extra_rails(self.user, limit=10, today=DAY_ONE)
        self.assertTrue(rails)
        self.assertLessEqual(len(rails), 5)
        for rail in rails:
            self.assertTrue(rail["items"])
            for key in ("id", "title", "items", "see_all", "total"):
                self.assertIn(key, rail)
            self.assertEqual(rail["see_all"], f"/browse/{rail['id']}")

        again = discovery.extra_rails(self.user, limit=10, today=DAY_ONE)
        self.assertEqual(
            [rail["id"] for rail in rails], [rail["id"] for rail in again]
        )

    def test_item_rotation_is_stable_per_slot_and_changes_across_slots(self):
        items = [{"hash": str(index)} for index in range(6)]
        first = discovery._rotate_items(items, self.user.id, 100, "rail")
        repeated = discovery._rotate_items(items, self.user.id, 100, "rail")
        self.assertEqual(first, repeated)

        changed = any(
            first != discovery._rotate_items(items, self.user.id, slot, "rail")
            for slot in range(101, 120)
        )
        self.assertTrue(changed)

    def test_rails_never_contain_hidden_for_regular_user(self):
        rails = discovery.extra_rails(self.user, limit=10, today=DAY_ONE)
        for rail in rails:
            for item in rail["items"]:
                self.assertNotEqual(item["hash"], self.hidden_movie.hash)

    def test_impressed_items_dropped_when_rail_keeps_four(self):
        # Six extra gems + six high-view fillers keep the median at 80, so
        # the gems rail holds 8 items; dropping one impressed leaves 7 (>=4).
        # Titles avoid ':' / trailing numbers so no collection rail appears.
        genre = Genre.objects.create(name="Gemland", hidden=False)
        words = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]
        gems = []
        for word in words:
            movie = Movie.objects.create(
                title=f"Gem {word}",
                tmdb_rating=8.0,
                views=0,
                date=date(2022, 1, 1),
            )
            movie.genre.add(genre)
            gems.append(movie)
            Movie.objects.create(
                title=f"Filler {word}",
                tmdb_rating=5.0,
                views=200,
                date=date(2022, 1, 1),
            )
        target = gems[0].hash
        with patch.object(
            discovery, "impressed_hashes", return_value={target}
        ):
            rails = discovery.extra_rails(self.user, limit=10, today=DAY_ONE)
        gems_rail = next(
            (rail for rail in rails if rail["id"] == "hidden_gems"), None
        )
        self.assertIsNotNone(gems_rail)
        hashes = {item["hash"] for item in gems_rail["items"]}
        self.assertNotIn(target, hashes)
        self.assertGreaterEqual(len(hashes), 4)

    def test_impressed_items_kept_when_rail_would_shrink_below_four(self):
        with patch.object(
            discovery,
            "impressed_hashes",
            return_value={self.unseen_drama.hash, self.unseen_doc.hash},
        ):
            rails = discovery.extra_rails(self.user, limit=10, today=DAY_ONE)
        gems_rail = next(
            (rail for rail in rails if rail["id"] == "hidden_gems"), None
        )
        # Only 2 gems exist; the filter would leave 0 (<4), so they stay.
        self.assertIsNotNone(gems_rail)
        self.assertEqual(len(gems_rail["items"]), 2)


class ImpressionsStoreTests(CacheTestMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("impr-user", password="x")

    def test_noop_when_redis_disabled(self):
        self.assertEqual(
            discovery.record_impressions(self.user, ["a", "b"]), 0
        )
        self.assertEqual(discovery.impressed_hashes(self.user), set())


class _FakeRedisClient:
    def __init__(self):
        self.sets = {}
        self.ttls = {}

    def sadd(self, key, *values):
        bucket = self.sets.setdefault(key, set())
        before = len(bucket)
        bucket.update(str(v) for v in values)
        return len(bucket) - before

    def expire(self, key, ttl):
        self.ttls[key] = ttl
        return True

    def sunion(self, keys):
        result = set()
        for key in keys:
            result |= self.sets.get(key, set())
        return result


class _FakeRedisCache:
    def __init__(self):
        self.enabled = True
        self.redis_client = _FakeRedisClient()


class ImpressionsFakeRedisTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("impr-real", password="x")

    def test_record_and_union_over_seven_days(self):
        fake = _FakeRedisCache()
        with patch("shared.cache.redis_cache", fake):
            stored = discovery.record_impressions(
                self.user, ["h1", "h2"], today=DAY_ONE
            )
            self.assertEqual(stored, 2)
            key = f"{settings.CACHE_KEY_PREFIX}:impr:{self.user.id}:20260701"
            self.assertIn(key, fake.redis_client.sets)
            self.assertEqual(
                fake.redis_client.ttls[key], 60 * 60 * 24 * 8
            )

            # Six days later the hash is still inside the 7-day union...
            self.assertEqual(
                discovery.impressed_hashes(
                    self.user, today=DAY_ONE + timedelta(days=6)
                ),
                {"h1", "h2"},
            )
            # ...but eight days later it is out of the window.
            self.assertEqual(
                discovery.impressed_hashes(
                    self.user, today=DAY_ONE + timedelta(days=8)
                ),
                set(),
            )


class DiscoveryViewsTests(BaseCatalogMixin, TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def _get(self, view, url, user, params=None, **view_kwargs):
        request = self.factory.get(url, params or {})
        force_authenticate(request, user=user)
        return view(request, **view_kwargs)

    def test_coverage_view_shape(self):
        response = self._get(
            discovery_coverage_view, "/discovery/coverage/", self.user
        )
        self.assertEqual(response.status_code, 200)
        for key in ("overall", "libraries", "least_explored_genres"):
            self.assertIn(key, response.data)

    def test_explore_view_regular_user_hidden_param_is_ignored(self):
        response = self._get(
            discovery_explore_view,
            "/discovery/explore/",
            self.user,
            {"hidden": "true", "limit": 20},
        )
        self.assertEqual(response.status_code, 200)
        hashes = {item["hash"] for item in response.data["deck"]}
        self.assertNotIn(self.hidden_movie.hash, hashes)
        self.assertEqual(hashes, self.unseen_hashes)

    def test_explore_view_superuser_hidden_mode_is_exclusive(self):
        response = self._get(
            discovery_explore_view,
            "/discovery/explore/",
            self.superuser,
            {"hidden": "true"},
        )
        hashes = {item["hash"] for item in response.data["deck"]}
        self.assertEqual(hashes, {self.hidden_movie.hash})

    def test_surprise_view_shape(self):
        response = self._get(
            discovery_surprise_view, "/discovery/surprise/", self.user
        )
        self.assertEqual(response.status_code, 200)
        for key in ("pick", "reason", "reason_tag"):
            self.assertIn(key, response.data)
        self.assertNotEqual(
            response.data["pick"]["hash"], self.hidden_movie.hash
        )

    def test_hidden_gems_view_respects_limit(self):
        response = self._get(
            discovery_hidden_gems_view,
            "/discovery/hidden-gems/",
            self.user,
            {"limit": 1},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)

    def test_browse_rail_view_paginates(self):
        response = self._get(
            browse_rail_view,
            "/browse/hidden_gems/",
            self.user,
            {"page": 1, "page_size": 1},
            rail_id="hidden_gems",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], "hidden_gems")
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(response.data["total_pages"], 2)
        self.assertEqual(len(response.data["results"]), 1)

    def test_browse_rail_view_unknown_rail_404(self):
        response = self._get(
            browse_rail_view,
            "/browse/nope/",
            self.user,
            rail_id="nope",
        )
        self.assertEqual(response.status_code, 404)


class SignalsBatchTests(BaseCatalogMixin, TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def _post(self, payload, user):
        request = self.factory.post("/signals/", payload, format="json")
        force_authenticate(request, user=user)
        return signals_batch_view(request)

    def test_accepts_new_signal_types(self):
        payload = {
            "signals": [
                {"type": "deck_like", "hash": self.unseen_action.hash},
                {"type": "deck_skip", "hash": self.unseen_drama.hash},
                {"type": "detail_view", "hash": self.unseen_doc.hash},
                {
                    "type": "surprise_accept",
                    "hash": self.unseen_action.hash,
                    "value": 2.0,
                    "metadata": {"surface": "surprise"},
                },
            ]
        }
        response = self._post(payload, self.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"accepted": 4, "rejected": 0})
        self.assertEqual(
            UserInteractionSignal.objects.filter(
                user=self.user,
                signal_type__in=(
                    "deck_like", "deck_skip", "detail_view", "surprise_accept"
                ),
            ).count(),
            4,
        )
        surprise = UserInteractionSignal.objects.get(
            user=self.user, signal_type="surprise_accept"
        )
        self.assertEqual(surprise.signal_value, 2.0)
        self.assertEqual(surprise.metadata, {"surface": "surprise"})

    def test_rejects_hidden_hash_for_regular_user(self):
        payload = {
            "signals": [
                {"type": "deck_like", "hash": self.hidden_movie.hash},
                {"type": "deck_like", "hash": self.ep_hidden_chain.hash},
                {"type": "deck_like", "hash": "no-such-hash"},
                {"type": "not_a_type", "hash": self.unseen_action.hash},
            ]
        }
        response = self._post(payload, self.user)
        self.assertEqual(response.data, {"accepted": 0, "rejected": 4})
        self.assertFalse(
            UserInteractionSignal.objects.filter(
                movie=self.hidden_movie
            ).exists()
        )

    def test_superuser_can_reference_hidden(self):
        payload = {
            "signals": [
                {"type": "deck_like", "hash": self.hidden_movie.hash},
            ]
        }
        response = self._post(payload, self.superuser)
        self.assertEqual(response.data, {"accepted": 1, "rejected": 0})
        self.assertTrue(
            UserInteractionSignal.objects.filter(
                user=self.superuser, movie=self.hidden_movie
            ).exists()
        )

    def test_accepts_public_episode_hash(self):
        payload = {
            "signals": [
                {"type": "detail_view", "hash": self.ep_unseen.hash},
            ]
        }
        response = self._post(payload, self.user)
        self.assertEqual(response.data, {"accepted": 1, "rejected": 0})
        self.assertTrue(
            UserInteractionSignal.objects.filter(
                user=self.user, episode=self.ep_unseen
            ).exists()
        )

    def test_dedupe_within_batch_and_within_window(self):
        entry = {"type": "deck_like", "hash": self.unseen_action.hash}
        response = self._post({"signals": [entry, dict(entry)]}, self.user)
        self.assertEqual(response.data, {"accepted": 2, "rejected": 0})
        self.assertEqual(
            UserInteractionSignal.objects.filter(
                user=self.user,
                movie=self.unseen_action,
                signal_type="deck_like",
            ).count(),
            1,
        )

        # Second request inside the 120s window: acknowledged, not stored.
        response = self._post({"signals": [dict(entry)]}, self.user)
        self.assertEqual(response.data, {"accepted": 1, "rejected": 0})
        self.assertEqual(
            UserInteractionSignal.objects.filter(
                user=self.user,
                movie=self.unseen_action,
                signal_type="deck_like",
            ).count(),
            1,
        )

    def test_play_start_batch_marks_movie_seen(self):
        response = self._post(
            {
                "signals": [
                    {"type": "play_start", "hash": self.unseen_doc.hash}
                ]
            },
            self.user,
        )
        self.assertEqual(response.data, {"accepted": 1, "rejected": 0})
        self.assertIn(
            self.unseen_doc.id, discovery.seen_movie_ids(self.user)
        )

    def test_invalid_payloads_return_400(self):
        self.assertEqual(self._post({}, self.user).status_code, 400)
        self.assertEqual(
            self._post({"signals": "nope"}, self.user).status_code, 400
        )
        too_many = {
            "signals": [
                {"type": "deck_like", "hash": "x"} for _ in range(101)
            ]
        }
        self.assertEqual(self._post(too_many, self.user).status_code, 400)

    def test_non_dict_entries_are_rejected_not_fatal(self):
        payload = {
            "signals": [
                "garbage",
                {"type": "deck_like", "hash": self.unseen_action.hash},
            ]
        }
        response = self._post(payload, self.user)
        self.assertEqual(response.data, {"accepted": 1, "rejected": 1})


class SignalsImpressionsTests(BaseCatalogMixin, TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def _post(self, payload, user):
        request = self.factory.post(
            "/signals/impressions/", payload, format="json"
        )
        force_authenticate(request, user=user)
        return signals_impressions_view(request)

    def test_stores_impressions(self):
        payload = {
            "hashes": [self.unseen_action.hash, self.unseen_drama.hash],
            "surface": "explore",
        }
        response = self._post(payload, self.user)
        self.assertEqual(response.status_code, 200)
        # Redis is mocked as disabled in tests: no-op stores 0.
        self.assertEqual(response.data, {"stored": 0})

    def test_invalid_body_returns_400(self):
        self.assertEqual(
            self._post({"hashes": "nope"}, self.user).status_code, 400
        )
        self.assertEqual(self._post({}, self.user).status_code, 400)
