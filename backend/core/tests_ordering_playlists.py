"""
Tests for list ordering (?ordering=) across paginated listings and for the
user playlist CRUD endpoints (create / rename / delete).

Every paginated surface accepts a whitelisted ``ordering`` parameter:
  /movies/               (already covered by the ViewSet suite)
  /contents/all/         name, created_date
  /contents/:hash/media/all/  name, date, created_date
  /photo-galleries/      title, created_date, views, photo_count
  /genres/ /tags/        name, created_date
  /watchlist/            title, date, duration (post-merge sort)
  /browse/:rail_id/      title, date, rating (re-sort of curated rail)
  /search/               (already covered by the search suite)

Unknown ordering values must fall back to each listing's default.
"""

from datetime import date

from django.contrib.auth.models import User
from rest_framework.test import APITestCase

from core.models import (
    Content,
    Genre,
    Media,
    Movie,
    Photo,
    PhotoCollection,
    Playlist,
    Tag,
    WatchList,
)
from core.test_mixins import RedisCacheMockMixin


class OrderingFixtureMixin(RedisCacheMockMixin):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("order-user", password="pw")
        cls.admin = User.objects.create_user(
            "order-admin", password="pw", is_superuser=True, is_staff=True
        )

        cls.movie_a = Movie.objects.create(
            title="Alpha Movie", date=date(2020, 1, 1), duration=100, hidden=False
        )
        cls.movie_b = Movie.objects.create(
            title="Bravo Movie", date=date(2022, 1, 1), duration=50, hidden=False
        )
        cls.movie_c = Movie.objects.create(
            title="Charlie Movie", date=date(2021, 1, 1), duration=75, hidden=False
        )

    def login(self, user=None):
        self.client.force_authenticate(user or self.user)


class ContentsOrderingTests(OrderingFixtureMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.content_b = Content.objects.create(name="Beta Library", hidden=False)
        cls.content_a = Content.objects.create(name="Alpha Library", hidden=False)

    def names(self, response):
        return [row["name"] for row in response.data["results"]]

    def test_contents_all_orders_by_name(self):
        self.login()
        response = self.client.get("/contents/all/", {"ordering": "name"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.names(response), ["Alpha Library", "Beta Library"]
        )

    def test_contents_all_default_is_newest_first(self):
        self.login()
        response = self.client.get("/contents/all/")
        self.assertEqual(response.status_code, 200)
        # content_a was created last -> first under -created_date
        self.assertEqual(self.names(response)[0], "Alpha Library")

    def test_contents_all_rejects_unknown_ordering(self):
        self.login()
        response = self.client.get(
            "/contents/all/", {"ordering": "'; DROP TABLE core_content;--"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.names(response)[0], "Alpha Library")

    def test_content_media_orders_by_name(self):
        library = Content.objects.create(name="Shows", hidden=False)
        Media.objects.create(content=library, name="Zulu Show", hidden=False)
        Media.objects.create(content=library, name="Alpha Show", hidden=False)

        self.login()
        response = self.client.get(
            f"/contents/{library.hash}/media/all/", {"ordering": "name"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["name"] for row in response.data["results"]],
            ["Alpha Show", "Zulu Show"],
        )


class TaxonomyOrderingTests(OrderingFixtureMixin, APITestCase):
    def test_genres_order_by_name_desc(self):
        Genre.objects.create(name="Action", hidden=False)
        Genre.objects.create(name="Western", hidden=False)
        self.login()
        response = self.client.get("/genres/", {"ordering": "-name"})
        self.assertEqual(response.status_code, 200)
        names = [row["name"] for row in response.data["results"]]
        self.assertEqual(names, sorted(names, reverse=True))

    def test_tags_default_order_is_name(self):
        Tag.objects.create(name="Zeta Actor", hidden=False)
        Tag.objects.create(name="Alpha Actor", hidden=False)
        self.login()
        response = self.client.get("/tags/")
        self.assertEqual(response.status_code, 200)
        names = [row["name"] for row in response.data["results"]]
        self.assertEqual(names, sorted(names))


class PhotoGalleryOrderingTests(OrderingFixtureMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.small = PhotoCollection.objects.create(
            title="Small Gallery", hidden=False, views=10
        )
        cls.big = PhotoCollection.objects.create(
            title="Big Gallery", hidden=False, views=3
        )
        for index in range(3):
            photo = Photo.objects.create(
                photo=f"photos/big-{index}.jpg", hidden=False
            )
            cls.big.photos.add(photo)
        one = Photo.objects.create(photo="photos/small-0.jpg", hidden=False)
        cls.small.photos.add(one)

    def titles(self, response):
        return [row["title"] for row in response.data["results"]]

    def test_orders_by_title(self):
        self.login()
        response = self.client.get("/photo-galleries/", {"ordering": "title"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.titles(response), ["Big Gallery", "Small Gallery"])

    def test_orders_by_photo_count_desc(self):
        self.login()
        response = self.client.get(
            "/photo-galleries/", {"ordering": "-photo_count"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.titles(response)[0], "Big Gallery")

    def test_orders_by_views(self):
        self.login()
        response = self.client.get("/photo-galleries/", {"ordering": "-views"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.titles(response)[0], "Small Gallery")


class WatchlistOrderingTests(OrderingFixtureMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        WatchList.objects.create(user=cls.user, movie=cls.movie_b)
        WatchList.objects.create(user=cls.user, movie=cls.movie_a)
        WatchList.objects.create(user=cls.user, movie=cls.movie_c)

    def titles(self, response):
        return [row["title"] for row in response.data["results"]]

    def test_default_is_recently_added_first(self):
        self.login()
        response = self.client.get("/watchlist/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.titles(response)[0], "Charlie Movie")

    def test_orders_by_title(self):
        self.login()
        response = self.client.get("/watchlist/", {"ordering": "title"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.titles(response),
            ["Alpha Movie", "Bravo Movie", "Charlie Movie"],
        )

    def test_orders_by_duration_desc(self):
        self.login()
        response = self.client.get("/watchlist/", {"ordering": "-duration"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.titles(response)[0], "Alpha Movie")

    def test_orders_by_release_date(self):
        self.login()
        response = self.client.get("/watchlist/", {"ordering": "date"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.titles(response)[0], "Alpha Movie")


class BrowseRailOrderingTests(OrderingFixtureMixin, APITestCase):
    def test_browse_rail_accepts_ordering(self):
        self.login()
        response = self.client.get(
            "/browse/hidden_gems/", {"ordering": "title"}
        )
        # Rail may be empty on this fixture; the contract is a 200 with the
        # standard paginated shape either way.
        self.assertEqual(response.status_code, 200)
        self.assertIn("results", response.data)
        titles = [row.get("title", "") for row in response.data["results"]]
        self.assertEqual(titles, sorted(titles, key=str.casefold))


class PlaylistCrudTests(OrderingFixtureMixin, APITestCase):
    def test_create_requires_name(self):
        self.login()
        response = self.client.post("/user/playlists/", {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_create_list_rename_delete_cycle(self):
        self.login()

        created = self.client.post(
            "/user/playlists/", {"name": "Road Trip"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        playlist_hash = created.data["hash"]
        self.assertEqual(created.data["name"], "Road Trip")
        self.assertFalse(created.data["hidden"])

        listed = self.client.get("/user/playlists/")
        self.assertEqual(listed.status_code, 200)
        self.assertIn(playlist_hash, [row["hash"] for row in listed.data])

        renamed = self.client.patch(
            f"/user/playlists/{playlist_hash}/",
            {"name": "Road Trip 2026"},
            format="json",
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.data["name"], "Road Trip 2026")

        add = self.client.post(
            f"/user/playlists/{playlist_hash}/add-movie/",
            {"movie_hash": self.movie_a.hash},
            format="json",
        )
        self.assertEqual(add.status_code, 200)

        detail = self.client.get(f"/user/playlists/{playlist_hash}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(
            [movie["hash"] for movie in detail.data["movies"]],
            [self.movie_a.hash],
        )

        deleted = self.client.delete(f"/user/playlists/{playlist_hash}/")
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(
            Playlist.objects.filter(hash=playlist_hash).exists()
        )

    def test_cannot_touch_other_users_playlist(self):
        other = User.objects.create_user("someone-else", password="pw")
        foreign = Playlist.objects.create(name="Foreign", user=other)

        self.login()
        for response in (
            self.client.get(f"/user/playlists/{foreign.hash}/"),
            self.client.patch(
                f"/user/playlists/{foreign.hash}/",
                {"name": "Hijack"},
                format="json",
            ),
            self.client.delete(f"/user/playlists/{foreign.hash}/"),
        ):
            self.assertEqual(response.status_code, 404)

    def test_hidden_mode_superuser_creates_hidden_playlist(self):
        self.login(self.admin)
        created = self.client.post(
            "/user/playlists/?hidden=true", {"name": "Vault"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        self.assertTrue(created.data["hidden"])

        # Invisible in the public listing, visible in hidden mode.
        public = self.client.get("/user/playlists/")
        self.assertNotIn("Vault", [row["name"] for row in public.data])
        hidden = self.client.get("/user/playlists/", {"hidden": "true"})
        self.assertIn("Vault", [row["name"] for row in hidden.data])

    def test_regular_user_never_creates_hidden_playlist(self):
        self.login()
        created = self.client.post(
            "/user/playlists/?hidden=true", {"name": "Sneaky"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        self.assertFalse(created.data["hidden"])
