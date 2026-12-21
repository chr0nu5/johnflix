"""
Search v2 tests (core/search.py).

The test suite runs on sqlite, so these tests exercise the portable fallback
engine end to end: legacy /search/ contract shape, genre/tag filters,
orderings, the basic hidden matrix (regular users never see hidden content)
and the suggest contract. The Postgres FTS/trigram path shares every builder,
filter and the sort/pagination code with the fallback; only the candidate
selection differs (verified manually against the dev Postgres dump).
"""

from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from core.models import (
    Content,
    Episode,
    Genre,
    Media,
    Movie,
    Season,
    Tag,
    WatchList,
)
from core.search import (
    SUGGEST_LIMIT,
    search_catalog,
    search_suggest_view,
    search_view_v2,
    suggest,
)

PAYLOAD_KEYS = {
    "results", "count", "page", "page_size", "total_pages",
    "has_next", "has_previous", "next", "previous",
}
MOVIE_ITEM_KEYS = {
    "hash", "title", "description", "cover", "backdrop", "date", "year",
    "type", "duration", "views", "created_date", "is_watchlist", "url",
}
EPISODE_ITEM_KEYS = MOVIE_ITEM_KEYS | {
    "season", "episode", "media_hash", "media_name", "content_hash", "content_name",
}
MEDIA_ITEM_KEYS = {
    "hash", "title", "description", "cover", "backdrop", "date", "year",
    "type", "seasons", "views", "content_hash", "content_name",
    "created_date", "is_watchlist", "url",
}
CONTENT_ITEM_KEYS = MOVIE_ITEM_KEYS
SUGGESTION_KEYS = {"type", "hash", "title", "subtitle", "cover", "url"}


class SearchFixtureMixin:
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_user(
            "search-admin", password="x", is_superuser=True
        )
        cls.regular = User.objects.create_user("search-user", password="x")

        cls.genre_action = Genre.objects.create(name="Action")
        cls.genre_drama = Genre.objects.create(name="Drama")
        cls.tag_cyber = Tag.objects.create(name="Cyberpunk")
        cls.tag_beta = Tag.objects.create(name="Betamax")
        cls.tag_hidden = Tag.objects.create(name="Secret tag", hidden=True)

        cls.movie_matrix = Movie.objects.create(
            title="Matrix", date=date(1999, 3, 31), views=500, duration=8160.0
        )
        cls.movie_matrix.genre.add(cls.genre_action)
        cls.movie_matrix.tag.add(cls.tag_cyber)

        cls.movie_reloaded = Movie.objects.create(
            title="Matrix Reloaded",
            description="Neo returns in the matrix sequel",
            date=date(2003, 5, 15),
            views=300,
            duration=8280.0,
        )
        cls.movie_reloaded.genre.add(cls.genre_action)

        cls.movie_other = Movie.objects.create(
            title="Alpha Beta", date=date(2010, 1, 1), views=10
        )
        cls.movie_other.genre.add(cls.genre_drama)

        cls.movie_hidden = Movie.objects.create(
            title="Matrix Hidden Cut", hidden=True, views=9999
        )

        cls.content = Content.objects.create(name="Shows")
        cls.content_hidden = Content.objects.create(name="Hidden Shows", hidden=True)

        cls.media_show = Media.objects.create(
            content=cls.content, name="Matrix The Show", date=date(2020, 2, 2)
        )
        cls.media_show.genre.add(cls.genre_drama)
        cls.media_show.tag.add(cls.tag_cyber)

        cls.media_hidden = Media.objects.create(
            content=cls.content, name="Matrix Hidden Show", hidden=True
        )
        cls.media_under_hidden_content = Media.objects.create(
            content=cls.content_hidden, name="Matrix Buried Show"
        )

        cls.season = Season.objects.create(media=cls.media_show, number=1)
        cls.season_hidden = Season.objects.create(
            media=cls.media_show, number=2, hidden=True
        )
        cls.season_of_hidden_media = Season.objects.create(
            media=cls.media_hidden, number=1
        )

        cls.episode = Episode.objects.create(
            season=cls.season, number=1, title="Matrix Pilot", views=42, duration=1800.0
        )
        cls.episode_hidden_flag = Episode.objects.create(
            season=cls.season, number=2, title="Matrix Hidden Episode", hidden=True
        )
        cls.episode_under_hidden_season = Episode.objects.create(
            season=cls.season_hidden, number=1, title="Matrix Under Hidden Season"
        )
        cls.episode_under_hidden_media = Episode.objects.create(
            season=cls.season_of_hidden_media, number=1, title="Matrix Under Hidden Media"
        )

        WatchList.objects.create(user=cls.regular, movie=cls.movie_matrix)

    @staticmethod
    def hashes(payload):
        return [item["hash"] for item in payload["results"]]


class SearchCatalogShapeTests(SearchFixtureMixin, TestCase):
    def test_payload_has_exact_legacy_keys(self):
        payload = search_catalog(query="matrix", user=self.regular)
        self.assertEqual(set(payload.keys()), PAYLOAD_KEYS)
        self.assertIsInstance(payload["results"], list)
        self.assertGreater(payload["count"], 0)

    def test_item_shapes_per_bucket(self):
        payload = search_catalog(query="matrix", page_size=100, user=self.regular)
        by_type = {}
        for item in payload["results"]:
            by_type.setdefault(item["type"], item)
        self.assertEqual(set(by_type), {"movie", "episode", "media", "content"} & set(by_type))
        self.assertEqual(set(by_type["movie"].keys()), MOVIE_ITEM_KEYS)
        self.assertEqual(set(by_type["episode"].keys()), EPISODE_ITEM_KEYS)
        self.assertEqual(set(by_type["media"].keys()), MEDIA_ITEM_KEYS)

    def test_content_item_shape(self):
        payload = search_catalog(query="shows", page_size=100, user=self.regular)
        contents = [i for i in payload["results"] if i["type"] == "content"]
        self.assertTrue(contents)
        self.assertEqual(set(contents[0].keys()), CONTENT_ITEM_KEYS)
        self.assertIsNone(contents[0]["duration"])
        self.assertEqual(contents[0]["url"], f"/content/{self.content.hash}")

    def test_relevance_key_never_leaks(self):
        payload = search_catalog(query="matrix", page_size=100, user=self.regular)
        for item in payload["results"]:
            self.assertNotIn("_relevance", item)

    def test_movie_item_values(self):
        payload = search_catalog(query="matrix reloaded", user=self.regular)
        item = next(i for i in payload["results"] if i["hash"] == self.movie_reloaded.hash)
        self.assertEqual(item["year"], 2003)
        self.assertEqual(item["date"], "2003-05-15")
        self.assertEqual(item["url"], f"/player/{self.movie_reloaded.hash}")
        self.assertFalse(item["is_watchlist"])

    def test_watchlist_flag(self):
        payload = search_catalog(query="matrix", page_size=100, user=self.regular)
        item = next(i for i in payload["results"] if i["hash"] == self.movie_matrix.hash)
        self.assertTrue(item["is_watchlist"])

    def test_episode_item_carries_show_context(self):
        payload = search_catalog(query="pilot", user=self.regular)
        item = next(i for i in payload["results"] if i["type"] == "episode")
        self.assertEqual(item["media_hash"], self.media_show.hash)
        self.assertEqual(item["media_name"], self.media_show.name)
        self.assertEqual(item["content_hash"], self.content.hash)
        self.assertEqual(item["season"], 1)
        self.assertEqual(item["episode"], 1)

    def test_media_item_season_count_excludes_hidden_seasons(self):
        payload = search_catalog(query="matrix the show", user=self.regular)
        item = next(i for i in payload["results"] if i["type"] == "media")
        self.assertEqual(item["seasons"], 1)  # season 2 is hidden

    def test_empty_query_browses_everything_visible(self):
        payload = search_catalog(user=self.regular, page_size=100)
        types = {i["type"] for i in payload["results"]}
        self.assertEqual(types, {"movie", "episode", "media", "content"})


class SearchCatalogFilterTests(SearchFixtureMixin, TestCase):
    def test_genre_filter(self):
        payload = search_catalog(
            genres=[self.genre_action.hash], page_size=100, user=self.regular
        )
        movie_hashes = {i["hash"] for i in payload["results"] if i["type"] == "movie"}
        self.assertEqual(movie_hashes, {self.movie_matrix.hash, self.movie_reloaded.hash})
        self.assertNotIn(self.movie_other.hash, self.hashes(payload))

    def test_tag_filter_reaches_episodes_through_media(self):
        payload = search_catalog(
            tags=[self.tag_cyber.hash], page_size=100, user=self.regular
        )
        by_type = {}
        for item in payload["results"]:
            by_type.setdefault(item["type"], set()).add(item["hash"])
        self.assertEqual(by_type.get("movie"), {self.movie_matrix.hash})
        self.assertEqual(by_type.get("media"), {self.media_show.hash})
        self.assertIn(self.episode.hash, by_type.get("episode", set()))

    def test_content_types_filter(self):
        payload = search_catalog(
            query="matrix", content_types=["movie"], page_size=100, user=self.regular
        )
        self.assertTrue(payload["results"])
        self.assertEqual({i["type"] for i in payload["results"]}, {"movie"})

    def test_content_types_accepts_csv(self):
        payload = search_catalog(
            query="matrix", content_types="movie,media", page_size=100, user=self.regular
        )
        self.assertEqual({i["type"] for i in payload["results"]}, {"movie", "media"})


class SearchCatalogOrderingTests(SearchFixtureMixin, TestCase):
    def test_relevance_exact_match_outranks_prefix_match(self):
        payload = search_catalog(query="matrix", page_size=100, user=self.regular)
        order = self.hashes(payload)
        # exact title (240) before prefix title (170)
        self.assertLess(
            order.index(self.movie_matrix.hash), order.index(self.movie_reloaded.hash)
        )

    def test_relevance_exact_match_first_within_movies(self):
        payload = search_catalog(
            query="alpha beta", content_types=["movie"], page_size=100, user=self.regular
        )
        self.assertEqual(payload["results"][0]["hash"], self.movie_other.hash)

    def test_ordering_title_ascending(self):
        payload = search_catalog(
            query="matrix", ordering="title", page_size=100, user=self.regular
        )
        titles = [(i["title"] or "").lower() for i in payload["results"]]
        self.assertEqual(titles, sorted(titles))

    def test_ordering_views_descending(self):
        payload = search_catalog(
            query="matrix", ordering="-views", page_size=100, user=self.regular
        )
        views = [i["views"] or 0 for i in payload["results"]]
        self.assertEqual(views, sorted(views, reverse=True))

    def test_default_ordering_without_query_is_created_date_desc(self):
        payload = search_catalog(content_types=["movie"], page_size=100, user=self.regular)
        created = [i["created_date"] or "" for i in payload["results"]]
        self.assertEqual(created, sorted(created, reverse=True))

    def test_unknown_ordering_falls_back_to_created_date(self):
        payload = search_catalog(
            query="matrix", ordering="-bogus", page_size=100, user=self.regular
        )
        created = [i["created_date"] or "" for i in payload["results"]]
        self.assertEqual(created, sorted(created, reverse=True))


class SearchCatalogPaginationTests(SearchFixtureMixin, TestCase):
    def test_pagination_links_and_flags(self):
        page1 = search_catalog(query="matrix", page=1, page_size=2, user=self.regular)
        self.assertEqual(page1["page"], 1)
        self.assertEqual(page1["page_size"], 2)
        self.assertTrue(page1["has_next"])
        self.assertFalse(page1["has_previous"])
        self.assertIsNone(page1["previous"])
        self.assertIn("/search/?", page1["next"])
        self.assertIn("page=2", page1["next"])
        self.assertIn("page_size=2", page1["next"])

        page2 = search_catalog(query="matrix", page=2, page_size=2, user=self.regular)
        self.assertTrue(page2["has_previous"])
        self.assertIn("page=1", page2["previous"])
        self.assertEqual(page1["count"], page2["count"])
        overlap = set(self.hashes(page1)) & set(self.hashes(page2))
        self.assertEqual(overlap, set())

    def test_page_size_clamped_to_100(self):
        payload = search_catalog(query="matrix", page_size=5000, user=self.regular)
        self.assertEqual(payload["page_size"], 100)

    def test_invalid_page_defaults_to_one(self):
        payload = search_catalog(query="matrix", page="junk", user=self.regular)
        self.assertEqual(payload["page"], 1)


class SearchHiddenMatrixTests(SearchFixtureMixin, TestCase):
    def test_public_mode_never_returns_hidden_anything(self):
        payload = search_catalog(query="matrix", page_size=100, user=self.regular)
        returned = set(self.hashes(payload))
        for forbidden in (
            self.movie_hidden.hash,
            self.media_hidden.hash,
            self.media_under_hidden_content.hash,
            self.episode_hidden_flag.hash,
            self.episode_under_hidden_season.hash,
            self.episode_under_hidden_media.hash,
            self.content_hidden.hash,
        ):
            self.assertNotIn(forbidden, returned)

    def test_hidden_mode_is_exclusive(self):
        payload = search_catalog(
            query="matrix", hidden_mode=True, page_size=100, user=self.superuser
        )
        returned = set(self.hashes(payload))
        self.assertIn(self.movie_hidden.hash, returned)
        self.assertIn(self.media_hidden.hash, returned)
        self.assertIn(self.episode_under_hidden_media.hash, returned)
        self.assertNotIn(self.movie_matrix.hash, returned)
        self.assertNotIn(self.episode.hash, returned)
        self.assertNotIn(self.media_show.hash, returned)


class SearchViewV2Tests(SearchFixtureMixin, TestCase):
    def call(self, user, **params):
        request = APIRequestFactory().get("/search/", params)
        force_authenticate(request, user=user)
        response = search_view_v2(request)
        response.render()
        return response

    def test_requires_authentication(self):
        request = APIRequestFactory().get("/search/", {"search": "matrix"})
        response = search_view_v2(request)
        self.assertEqual(response.status_code, 401)

    def test_contract_shape_through_view(self):
        response = self.call(self.regular, search="matrix")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data.keys()), PAYLOAD_KEYS)

    def test_regular_user_cannot_force_hidden_mode(self):
        response = self.call(self.regular, search="matrix", hidden="true", page_size=100)
        returned = {i["hash"] for i in response.data["results"]}
        self.assertNotIn(self.movie_hidden.hash, returned)
        self.assertIn(self.movie_matrix.hash, returned)

    def test_superuser_hidden_mode_via_view(self):
        response = self.call(self.superuser, search="matrix", hidden="true", page_size=100)
        returned = {i["hash"] for i in response.data["results"]}
        self.assertIn(self.movie_hidden.hash, returned)
        self.assertNotIn(self.movie_matrix.hash, returned)

    def test_next_url_preserves_request_params(self):
        response = self.call(self.regular, search="matrix", page_size="2")
        self.assertIn("search=matrix", response.data["next"])


class SuggestTests(SearchFixtureMixin, TestCase):
    def test_suggestion_shape(self):
        rows = suggest("matrix", user=self.regular)
        self.assertTrue(rows)
        for row in rows:
            self.assertEqual(set(row.keys()), SUGGESTION_KEYS)
        types = {r["type"] for r in rows}
        self.assertLessEqual(
            types, {"movie", "episode", "media", "content", "genre", "tag"}
        )

    def test_limit_is_capped_at_eight(self):
        for i in range(12):
            Movie.objects.create(title=f"Matrix clone {i}")
        rows = suggest("matrix", user=self.regular, limit=50)
        self.assertLessEqual(len(rows), SUGGEST_LIMIT)

    def test_prefix_matches_outrank_contains_matches(self):
        rows = suggest("beta", user=self.regular)
        titles = [r["title"] for r in rows]
        self.assertIn("Betamax", titles)  # prefix (tag)
        self.assertIn("Alpha Beta", titles)  # contains (movie)
        self.assertLess(titles.index("Betamax"), titles.index("Alpha Beta"))

    def test_hidden_items_never_suggested_to_regular_users(self):
        rows = suggest("matrix", user=self.regular)
        hashes = {r["hash"] for r in rows}
        self.assertNotIn(self.movie_hidden.hash, hashes)
        self.assertNotIn(self.media_hidden.hash, hashes)
        rows = suggest("secret", user=self.regular)
        self.assertNotIn(self.tag_hidden.hash, {r["hash"] for r in rows})

    def test_hidden_mode_suggests_only_hidden(self):
        rows = suggest("matrix", hidden_mode=True, user=self.superuser)
        hashes = {r["hash"] for r in rows}
        self.assertIn(self.movie_hidden.hash, hashes)
        self.assertNotIn(self.movie_matrix.hash, hashes)

    def test_empty_query_returns_nothing(self):
        self.assertEqual(suggest("", user=self.regular), [])
        self.assertEqual(suggest("   ", user=self.regular), [])

    def test_genre_and_tag_suggestions(self):
        rows = suggest("action", user=self.regular)
        genre_rows = [r for r in rows if r["type"] == "genre"]
        self.assertTrue(genre_rows)
        self.assertEqual(genre_rows[0]["hash"], self.genre_action.hash)
        self.assertEqual(genre_rows[0]["subtitle"], "Genre")
        self.assertEqual(genre_rows[0]["url"], f"/search?genre={self.genre_action.hash}")

    def test_movie_suggestion_fields(self):
        rows = suggest("matrix reloaded", user=self.regular)
        row = next(r for r in rows if r["hash"] == self.movie_reloaded.hash)
        self.assertEqual(row["type"], "movie")
        self.assertEqual(row["subtitle"], "2003 · Movie")
        self.assertEqual(row["url"], f"/player/{self.movie_reloaded.hash}")


class SuggestViewTests(SearchFixtureMixin, TestCase):
    def call(self, user, **params):
        request = APIRequestFactory().get("/search/suggest/", params)
        force_authenticate(request, user=user)
        response = search_suggest_view(request)
        response.render()
        return response

    def test_requires_authentication(self):
        request = APIRequestFactory().get("/search/suggest/", {"q": "matrix"})
        response = search_suggest_view(request)
        self.assertEqual(response.status_code, 401)

    def test_contract_shape(self):
        response = self.call(self.regular, q="matrix")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data.keys()), {"suggestions"})
        self.assertLessEqual(len(response.data["suggestions"]), SUGGEST_LIMIT)
        for row in response.data["suggestions"]:
            self.assertEqual(set(row.keys()), SUGGESTION_KEYS)

    def test_regular_user_hidden_param_ignored(self):
        response = self.call(self.regular, q="matrix", hidden="true")
        hashes = {r["hash"] for r in response.data["suggestions"]}
        self.assertNotIn(self.movie_hidden.hash, hashes)
