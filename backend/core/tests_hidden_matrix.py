"""
Endpoint-level hidden-mode matrix.

core.visibility is the single enforcement path; these tests prove every
endpoint touched by the refactor honors the exclusive semantics:
- anon -> 401 everywhere
- regular users -> only fully-public chains, hidden param ignored
- superuser without ?hidden=true -> only fully-public chains
- superuser with ?hidden=true -> ONLY effectively-hidden objects
  (superusers in hidden mode do NOT see public objects)
- hidden hashes NEVER appear in public list payloads
- write paths (progress, playlist membership) 404 on hidden refs for
  regular users

Module-level unit tests for core.visibility live in tests_visibility.py.
"""

import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient

from core.models import (
    Content,
    Episode,
    Genre,
    Media,
    Movie,
    Playlist,
    Progress,
    Season,
    Tag,
    WatchList,
)
from core.permissions import CanAccessHiddenContent


class ViewsCacheMockMixin:
    """Mock the redis_cache name bound inside core.views (deterministic misses)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.views_cache_patcher = patch("core.views.redis_cache")
        cls.views_cache = cls.views_cache_patcher.start()
        cls.views_cache.enabled = False
        cls.views_cache.get_global.return_value = None
        cls.views_cache.get_user.return_value = None
        cls.views_cache.set_global.return_value = True
        cls.views_cache.set_user.return_value = True
        cls.views_cache.invalidate_user.return_value = 0

    @classmethod
    def tearDownClass(cls):
        cls.views_cache_patcher.stop()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.views_cache.get_global.return_value = None


class HiddenMatrixFixtureMixin(ViewsCacheMockMixin):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_user(
            "matrix-admin", password="x", is_superuser=True
        )
        cls.regular = User.objects.create_user("matrix-user", password="x")
        cls.other = User.objects.create_user("matrix-other", password="x")

        cls.movie_public = Movie.objects.create(
            title="Matrix Public Movie", hidden=False, duration=100.0,
            media="videos/movie-pub.mp4",
        )
        cls.movie_hidden = Movie.objects.create(
            title="Matrix Hidden Movie", hidden=True, duration=100.0,
            media="videos/movie-hid.mp4",
        )

        cls.content_pub = Content.objects.create(name="Matrix Pub Content")
        cls.content_hidden = Content.objects.create(
            name="Matrix Hidden Content", hidden=True
        )

        cls.media_pub = Media.objects.create(
            content=cls.content_pub, name="Matrix Pub Media"
        )
        cls.media_hidden = Media.objects.create(
            content=cls.content_pub, name="Matrix Hidden Media", hidden=True
        )
        cls.media_uhc = Media.objects.create(
            content=cls.content_hidden, name="Matrix Media Under Hidden Content"
        )

        cls.season_pub = Season.objects.create(media=cls.media_pub, number=1)
        cls.season_hidden = Season.objects.create(
            media=cls.media_pub, number=2, hidden=True
        )
        cls.season_uhm = Season.objects.create(media=cls.media_hidden, number=1)
        cls.season_uhc = Season.objects.create(media=cls.media_uhc, number=1)

        def make_episode(season, number, slug, hidden=False):
            return Episode.objects.create(
                season=season,
                number=number,
                title=f"Matrix Ep {slug}",
                hidden=hidden,
                duration=100.0,
                media=f"videos/{slug}.mp4",
            )

        cls.ep1 = make_episode(cls.season_pub, 1, "pub-1")
        cls.ep2_hidden = make_episode(cls.season_pub, 2, "hid-2", hidden=True)
        cls.ep3 = make_episode(cls.season_pub, 3, "pub-3")
        cls.ep4_hidden = make_episode(cls.season_pub, 4, "hid-4", hidden=True)
        cls.ep_uhs = make_episode(cls.season_hidden, 1, "under-hidden-season")
        cls.ep_uhm = make_episode(cls.season_uhm, 1, "under-hidden-media")
        cls.ep_uhc = make_episode(cls.season_uhc, 1, "under-hidden-content")

        cls.genre_pub = Genre.objects.create(name="Matrix Public Genre")
        cls.genre_hidden_only = Genre.objects.create(name="Matrix HiddenOnly Genre")
        cls.genre_uhc = Genre.objects.create(name="Matrix UHC Genre")
        cls.media_pub.genre.add(cls.genre_pub)
        cls.media_hidden.genre.add(cls.genre_hidden_only)
        cls.media_uhc.genre.add(cls.genre_uhc)

        cls.tag_hidden_only = Tag.objects.create(name="Matrix HiddenOnly Tag")
        cls.tag_ep_hidden = Tag.objects.create(name="Matrix HiddenEp Tag")
        cls.tag_ep_pub = Tag.objects.create(name="Matrix PubEp Tag")
        cls.media_hidden.tag.add(cls.tag_hidden_only)
        cls.ep2_hidden.tag.add(cls.tag_ep_hidden)
        cls.ep1.tag.add(cls.tag_ep_pub)

        cls.pl_user_pub = Playlist.objects.create(
            name="Matrix User Playlist", user=cls.regular
        )
        cls.pl_user_pub.movies.add(cls.movie_public)
        cls.pl_user_hidden = Playlist.objects.create(
            name="Matrix User Hidden Playlist", user=cls.regular, hidden=True
        )
        cls.pl_admin_pub = Playlist.objects.create(
            name="Matrix Admin Playlist", user=cls.superuser
        )
        cls.pl_admin_hidden = Playlist.objects.create(
            name="Matrix Admin Hidden Playlist", user=cls.superuser, hidden=True
        )

        # Watch progress: regular on a public and a chain-hidden episode;
        # superuser on a public and an own-flag hidden episode.
        Progress.objects.create(user=cls.regular, episode=cls.ep1, time=10.0)
        Progress.objects.create(user=cls.regular, episode=cls.ep_uhm, time=10.0)
        Progress.objects.create(user=cls.superuser, episode=cls.ep1, time=10.0)
        Progress.objects.create(user=cls.superuser, episode=cls.ep2_hidden, time=10.0)

        cls.hidden_hashes = {
            "movie_hidden": cls.movie_hidden.hash,
            "content_hidden": cls.content_hidden.hash,
            "media_hidden": cls.media_hidden.hash,
            "media_uhc": cls.media_uhc.hash,
            "season_hidden": cls.season_hidden.hash,
            "season_uhm": cls.season_uhm.hash,
            "season_uhc": cls.season_uhc.hash,
            "ep2_hidden": cls.ep2_hidden.hash,
            "ep4_hidden": cls.ep4_hidden.hash,
            "ep_uhs": cls.ep_uhs.hash,
            "ep_uhm": cls.ep_uhm.hash,
            "ep_uhc": cls.ep_uhc.hash,
            "pl_user_hidden": cls.pl_user_hidden.hash,
        }

    def auth(self, user):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def get(self, user, path, **params):
        return self.auth(user).get(path, params or None)

    def hashes(self, payload):
        """Collect hash values from a list (or paginated dict) payload."""
        items = payload["results"] if isinstance(payload, dict) else payload
        return {item["hash"] for item in items}


class AnonymousAccessTests(HiddenMatrixFixtureMixin, TestCase):
    def test_all_endpoints_require_auth(self):
        client = APIClient()
        get_paths = [
            "/movies/",
            "/episodes/",
            "/contents/",
            "/contents/all/",
            f"/movies/{self.movie_public.hash}/",
            f"/episodes/{self.ep1.hash}/",
            f"/media/{self.media_pub.hash}/",
            f"/media/{self.media_pub.hash}/seasons/",
            f"/contents/{self.content_pub.hash}/",
            f"/contents/{self.content_pub.hash}/media/",
            "/user/playlists/",
            f"/movies/{self.movie_public.hash}/subtitle-realtime/",
        ]
        for path in get_paths:
            self.assertEqual(client.get(path).status_code, 401, path)
        self.assertEqual(
            client.post(
                "/movies/progress/",
                {"hash": self.movie_public.hash, "time": 1},
                format="json",
            ).status_code,
            401,
        )


class EpisodeDetailMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def detail(self, user, episode, **params):
        return self.get(user, f"/episodes/{episode.hash}/", **params)

    def test_regular_public_episode_ok(self):
        response = self.detail(self.regular, self.ep1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["hash"], self.ep1.hash)

    def test_regular_hidden_episode_404(self):
        self.assertEqual(self.detail(self.regular, self.ep2_hidden).status_code, 404)

    def test_regular_chain_hidden_404(self):
        self.assertEqual(self.detail(self.regular, self.ep_uhs).status_code, 404)
        self.assertEqual(self.detail(self.regular, self.ep_uhm).status_code, 404)
        self.assertEqual(self.detail(self.regular, self.ep_uhc).status_code, 404)

    def test_regular_hidden_param_ignored(self):
        response = self.detail(self.regular, self.ep2_hidden, hidden="true")
        self.assertEqual(response.status_code, 404)

    def test_superuser_public_mode_hidden_404(self):
        self.assertEqual(self.detail(self.superuser, self.ep2_hidden).status_code, 404)

    def test_superuser_hidden_mode_sees_hidden(self):
        response = self.detail(self.superuser, self.ep2_hidden, hidden="true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["hash"], self.ep2_hidden.hash)

    def test_superuser_hidden_mode_sees_chain_hidden(self):
        response = self.detail(self.superuser, self.ep_uhm, hidden="true")
        self.assertEqual(response.status_code, 200)

    def test_superuser_hidden_mode_public_404(self):
        self.assertEqual(
            self.detail(self.superuser, self.ep1, hidden="true").status_code, 404
        )

    def test_public_neighbors_skip_hidden(self):
        data = self.detail(self.regular, self.ep1).json()
        self.assertIsNone(data["previous_episode"])
        self.assertEqual(data["next_episode"]["hash"], self.ep3.hash)

    def test_hidden_mode_neighbors_are_hidden(self):
        data = self.detail(self.superuser, self.ep2_hidden, hidden="true").json()
        self.assertIsNone(data["previous_episode"])
        self.assertEqual(data["next_episode"]["hash"], self.ep4_hidden.hash)


class MovieDetailMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def detail(self, user, movie, **params):
        return self.get(user, f"/movies/{movie.hash}/", **params)

    def test_regular_public_ok(self):
        response = self.detail(self.regular, self.movie_public)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["hash"], self.movie_public.hash)

    def test_regular_hidden_404_even_with_param(self):
        self.assertEqual(self.detail(self.regular, self.movie_hidden).status_code, 404)
        self.assertEqual(
            self.detail(self.regular, self.movie_hidden, hidden="true").status_code,
            404,
        )

    def test_superuser_modes_are_exclusive(self):
        self.assertEqual(
            self.detail(self.superuser, self.movie_hidden).status_code, 404
        )
        self.assertEqual(
            self.detail(self.superuser, self.movie_hidden, hidden="true").status_code,
            200,
        )
        self.assertEqual(
            self.detail(self.superuser, self.movie_public, hidden="true").status_code,
            404,
        )


class MediaEndpointsMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def test_regular_public_media_detail(self):
        response = self.get(self.regular, f"/media/{self.media_pub.hash}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["seasons"], 1)  # hidden season excluded
        self.assertEqual(data["duration"], 200.0)  # ep1 + ep3 only

    def test_regular_hidden_media_404(self):
        self.assertEqual(
            self.get(self.regular, f"/media/{self.media_hidden.hash}/").status_code,
            404,
        )
        self.assertEqual(
            self.get(self.regular, f"/media/{self.media_uhc.hash}/").status_code, 404
        )

    def test_superuser_media_modes_exclusive(self):
        self.assertEqual(
            self.get(self.superuser, f"/media/{self.media_hidden.hash}/").status_code,
            404,
        )
        response = self.get(
            self.superuser, f"/media/{self.media_hidden.hash}/", hidden="true"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["seasons"], 1)
        self.assertEqual(
            self.get(
                self.superuser, f"/media/{self.media_pub.hash}/", hidden="true"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.get(
                self.superuser, f"/media/{self.media_uhc.hash}/", hidden="true"
            ).status_code,
            200,
        )

    def test_seasons_list_filters_by_mode(self):
        response = self.get(self.regular, f"/media/{self.media_pub.hash}/seasons/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.season_pub.hash})

        response = self.get(
            self.superuser, f"/media/{self.media_hidden.hash}/seasons/", hidden="true"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.season_uhm.hash})

        self.assertEqual(
            self.get(self.regular, f"/media/{self.media_hidden.hash}/seasons/").status_code,
            404,
        )

    def test_season_episodes_filter_by_mode(self):
        response = self.get(
            self.regular, f"/media/{self.media_pub.hash}/seasons/1/episodes/"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.hashes(response.json()), {self.ep1.hash, self.ep3.hash}
        )

    def test_hidden_season_episodes_404_for_regular(self):
        self.assertEqual(
            self.get(
                self.regular, f"/media/{self.media_pub.hash}/seasons/2/episodes/"
            ).status_code,
            404,
        )

    def test_hidden_chain_episodes_for_superuser_hidden_mode(self):
        response = self.get(
            self.superuser,
            f"/media/{self.media_hidden.hash}/seasons/1/episodes/",
            hidden="true",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.ep_uhm.hash})

        self.assertEqual(
            self.get(
                self.superuser,
                f"/media/{self.media_pub.hash}/seasons/1/episodes/",
                hidden="true",
            ).status_code,
            404,
        )


class ContentDetailMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def test_regular_public_content_no_hidden_metadata(self):
        response = self.get(self.regular, f"/contents/{self.content_pub.hash}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        genre_names = {g["name"] for g in data["genres"]}
        tag_names = {t["name"] for t in data["tags"]}
        self.assertIn("Matrix Public Genre", genre_names)
        self.assertNotIn("Matrix HiddenOnly Genre", genre_names)
        self.assertIn("Matrix PubEp Tag", tag_names)
        self.assertNotIn("Matrix HiddenOnly Tag", tag_names)
        self.assertNotIn("Matrix HiddenEp Tag", tag_names)
        self.assertEqual(data["preview_episode"]["hash"], self.ep1.hash)

    def test_regular_hidden_content_404(self):
        self.assertEqual(
            self.get(self.regular, f"/contents/{self.content_hidden.hash}/").status_code,
            404,
        )

    def test_superuser_modes_exclusive(self):
        self.assertEqual(
            self.get(
                self.superuser, f"/contents/{self.content_hidden.hash}/"
            ).status_code,
            404,
        )
        response = self.get(
            self.superuser, f"/contents/{self.content_hidden.hash}/", hidden="true"
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["preview_episode"]["hash"], self.ep_uhc.hash)
        self.assertIn(
            "Matrix UHC Genre", {g["name"] for g in data["genres"]}
        )
        self.assertEqual(
            self.get(
                self.superuser, f"/contents/{self.content_pub.hash}/", hidden="true"
            ).status_code,
            404,
        )


class ContentListsMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def test_contents_all_public_mode(self):
        response = self.get(self.regular, "/contents/all/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(self.hashes(payload), {self.content_pub.hash})
        item = payload["results"][0]
        self.assertEqual(item["preview_episode"]["hash"], self.ep1.hash)

    def test_contents_all_hidden_mode_shows_hidden_library(self):
        response = self.get(self.superuser, "/contents/all/", hidden="true")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(self.hashes(payload), {self.content_hidden.hash})
        item = payload["results"][0]
        self.assertEqual(item["preview_episode"]["hash"], self.ep_uhc.hash)

    def test_recently_added_by_mode(self):
        public = self.get(self.regular, "/contents/recently-added/")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(self.hashes(public.json()), {self.content_pub.hash})

        hidden = self.get(self.superuser, "/contents/recently-added/", hidden="true")
        self.assertEqual(hidden.status_code, 200)
        self.assertEqual(self.hashes(hidden.json()), {self.content_hidden.hash})

    def test_recommended_never_leaks_hidden(self):
        response = self.get(self.regular, "/contents/recommended/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.content_hidden.hash, json.dumps(response.json()))

    def test_continue_watching_public_mode(self):
        response = self.get(self.regular, "/contents/continue-watching/")
        self.assertEqual(response.status_code, 200)
        items = response.json()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "content")
        self.assertEqual(items[0]["preview_episode"]["hash"], self.ep1.hash)

    def test_continue_watching_superuser_strict_modes(self):
        public = self.get(self.superuser, "/contents/continue-watching/")
        self.assertEqual(public.status_code, 200)
        body = json.dumps(public.json())
        self.assertIn(self.ep1.hash, body)
        self.assertNotIn(self.ep2_hidden.hash, body)

        hidden = self.get(self.superuser, "/contents/continue-watching/", hidden="true")
        self.assertEqual(hidden.status_code, 200)
        body = json.dumps(hidden.json())
        self.assertIn(self.ep2_hidden.hash, body)
        self.assertNotIn(self.ep1.hash, body)


class ContentMediaEndpointsMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def test_media_list_public_mode(self):
        response = self.get(self.regular, f"/contents/{self.content_pub.hash}/media/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.media_pub.hash})

    def test_media_list_hidden_root_404_for_regular(self):
        self.assertEqual(
            self.get(
                self.regular, f"/contents/{self.content_hidden.hash}/media/"
            ).status_code,
            404,
        )

    def test_media_list_hidden_mode(self):
        response = self.get(
            self.superuser, f"/contents/{self.content_hidden.hash}/media/", hidden="true"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.media_uhc.hash})

        self.assertEqual(
            self.get(
                self.superuser, f"/contents/{self.content_pub.hash}/media/", hidden="true"
            ).status_code,
            404,
        )

    def test_media_list_paginated(self):
        response = self.get(
            self.regular, f"/contents/{self.content_pub.hash}/media/all/"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(self.hashes(payload), {self.media_pub.hash})

    def test_media_recommended_no_hidden(self):
        response = self.get(
            self.regular, f"/contents/{self.content_pub.hash}/media/recommended/"
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.media_hidden.hash, json.dumps(response.json()))

    def test_media_continue_watching_no_superuser_mixing(self):
        # Regular: only the public-chain episode's media shows up.
        response = self.get(
            self.regular,
            f"/contents/{self.content_pub.hash}/media/continue-watching/",
        )
        self.assertEqual(response.status_code, 200)
        items = response.json()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "media")
        self.assertEqual(items[0]["preview_episode"]["hash"], self.ep1.hash)

        # Superuser in public mode: hidden progress must NOT be mixed in.
        response = self.get(
            self.superuser,
            f"/contents/{self.content_pub.hash}/media/continue-watching/",
        )
        self.assertEqual(response.status_code, 200)
        body = json.dumps(response.json())
        self.assertIn(self.ep1.hash, body)
        self.assertNotIn(self.ep2_hidden.hash, body)

        # Superuser in hidden mode: public content root itself is 404 (strict).
        self.assertEqual(
            self.get(
                self.superuser,
                f"/contents/{self.content_pub.hash}/media/continue-watching/",
                hidden="true",
            ).status_code,
            404,
        )


class WritePathMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def post_progress(self, user, obj):
        return self.auth(user).post(
            "/movies/progress/", {"hash": obj.hash, "time": 5}, format="json"
        )

    def test_progress_public_ok(self):
        self.assertEqual(self.post_progress(self.regular, self.movie_public).status_code, 200)
        self.assertEqual(self.post_progress(self.regular, self.ep1).status_code, 200)

    def test_progress_hidden_movie_404_and_not_written(self):
        response = self.post_progress(self.regular, self.movie_hidden)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            Progress.objects.filter(user=self.regular, movie=self.movie_hidden).exists()
        )

    def test_progress_chain_hidden_episode_404(self):
        self.assertEqual(self.post_progress(self.regular, self.ep_uhc).status_code, 404)
        self.assertEqual(self.post_progress(self.regular, self.ep2_hidden).status_code, 404)

    def test_progress_superuser_can_reference_hidden(self):
        self.assertEqual(
            self.post_progress(self.superuser, self.movie_hidden).status_code, 200
        )

    def test_playlist_add_hidden_movie_404_not_added(self):
        response = self.auth(self.regular).post(
            f"/user/playlists/{self.pl_user_pub.hash}/add-movie/",
            {"movie_hash": self.movie_hidden.hash},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.movie_hidden, self.pl_user_pub.movies.all())

    def test_playlist_add_public_movie_ok(self):
        response = self.auth(self.regular).post(
            f"/user/playlists/{self.pl_user_pub.hash}/add-movie/",
            {"movie_hash": self.movie_public.hash},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

    def test_playlist_add_hidden_movie_superuser_ok(self):
        response = self.auth(self.superuser).post(
            f"/user/playlists/{self.pl_admin_pub.hash}/add-movie/",
            {"movie_hash": self.movie_hidden.hash},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.movie_hidden, self.pl_admin_pub.movies.all())

    def test_playlist_remove_hidden_movie_404(self):
        response = self.auth(self.regular).post(
            f"/user/playlists/{self.pl_user_pub.hash}/remove-movie/",
            {"movie_hash": self.movie_hidden.hash},
            format="json",
        )
        self.assertEqual(response.status_code, 404)


class UserPlaylistsMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def test_regular_sees_only_public_own_playlists(self):
        response = self.get(self.regular, "/user/playlists/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.pl_user_pub.hash})

    def test_regular_hidden_param_ignored(self):
        response = self.get(self.regular, "/user/playlists/", hidden="true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.pl_user_pub.hash})

    def test_superuser_hidden_mode_only_hidden_own(self):
        response = self.get(self.superuser, "/user/playlists/", hidden="true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.hashes(response.json()), {self.pl_admin_hidden.hash})

    def test_detail_respects_mode_and_ownership(self):
        ok = self.get(self.regular, f"/user/playlists/{self.pl_user_pub.hash}/")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["hash"], self.pl_user_pub.hash)

        self.assertEqual(
            self.get(
                self.regular, f"/user/playlists/{self.pl_user_hidden.hash}/"
            ).status_code,
            404,
        )
        # Someone else's playlist is invisible regardless of mode.
        self.assertEqual(
            self.get(
                self.regular, f"/user/playlists/{self.pl_admin_pub.hash}/"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.get(
                self.superuser,
                f"/user/playlists/{self.pl_admin_hidden.hash}/",
                hidden="true",
            ).status_code,
            200,
        )


class SubtitleRealtimeMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def test_get_public_movie_ok(self):
        response = self.get(
            self.regular, f"/movies/{self.movie_public.hash}/subtitle-realtime/"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "pending")

    def test_get_hidden_movie_404_for_regular(self):
        self.assertEqual(
            self.get(
                self.regular, f"/movies/{self.movie_hidden.hash}/subtitle-realtime/"
            ).status_code,
            404,
        )

    def test_get_chain_hidden_episode_404_for_regular(self):
        self.assertEqual(
            self.get(
                self.regular, f"/episodes/{self.ep_uhm.hash}/subtitle-realtime/"
            ).status_code,
            404,
        )

    def test_get_superuser_modes_exclusive(self):
        self.assertEqual(
            self.get(
                self.superuser,
                f"/movies/{self.movie_hidden.hash}/subtitle-realtime/",
                hidden="true",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.get(
                self.superuser, f"/movies/{self.movie_hidden.hash}/subtitle-realtime/"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.get(
                self.superuser,
                f"/movies/{self.movie_public.hash}/subtitle-realtime/",
                hidden="true",
            ).status_code,
            404,
        )

    def test_post_hidden_ref_404_before_permission_leak(self):
        response = self.auth(self.regular).post(
            f"/movies/{self.movie_hidden.hash}/subtitle-realtime/", {}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_post_public_still_403_for_regular(self):
        response = self.auth(self.regular).post(
            f"/movies/{self.movie_public.hash}/subtitle-realtime/", {}, format="json"
        )
        self.assertEqual(response.status_code, 403)


class ViewSetListMatrixTests(HiddenMatrixFixtureMixin, TestCase):
    def test_movies_list_by_mode(self):
        public = self.get(self.regular, "/movies/")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(self.hashes(public.json()), {self.movie_public.hash})

        ignored = self.get(self.regular, "/movies/", hidden="true")
        self.assertEqual(self.hashes(ignored.json()), {self.movie_public.hash})

        hidden = self.get(self.superuser, "/movies/", hidden="true")
        self.assertEqual(self.hashes(hidden.json()), {self.movie_hidden.hash})

    def test_contents_list_by_mode(self):
        public = self.get(self.regular, "/contents/")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(self.hashes(public.json()), {self.content_pub.hash})

        hidden = self.get(self.superuser, "/contents/", hidden="true")
        self.assertEqual(self.hashes(hidden.json()), {self.content_hidden.hash})

    def test_episodes_list_enforces_chain_both_modes(self):
        public = self.get(self.regular, "/episodes/")
        self.assertEqual(public.status_code, 200)
        self.assertEqual(self.hashes(public.json()), {self.ep1.hash, self.ep3.hash})

        hidden = self.get(self.superuser, "/episodes/", hidden="true")
        self.assertEqual(
            self.hashes(hidden.json()),
            {
                self.ep2_hidden.hash,
                self.ep4_hidden.hash,
                self.ep_uhs.hash,
                self.ep_uhm.hash,
                self.ep_uhc.hash,
            },
        )

    def test_episodes_list_watchlist_is_per_user(self):
        # Regression guard for the removed cache_page decorator that used to
        # serve one user's is_watchlist to everyone.
        WatchList.objects.create(user=self.regular, episode=self.ep1)

        mine = self.get(self.regular, "/episodes/").json()["results"]
        theirs = self.get(self.other, "/episodes/").json()["results"]
        mine_ep1 = next(i for i in mine if i["hash"] == self.ep1.hash)
        theirs_ep1 = next(i for i in theirs if i["hash"] == self.ep1.hash)
        self.assertTrue(mine_ep1["is_watchlist"])
        self.assertFalse(theirs_ep1["is_watchlist"])

    def test_movie_list_cache_hit_overlay_alignment(self):
        WatchList.objects.create(user=self.regular, movie=self.movie_public)
        WatchList.objects.create(user=self.regular, movie=self.movie_hidden)
        cached = {
            "count": 2,
            "results": [
                {"hash": self.movie_public.hash, "is_watchlist": False},
                {"hash": self.movie_hidden.hash, "is_watchlist": False},
            ],
        }
        self.views_cache.get_global.return_value = cached

        response = self.get(self.regular, "/movies/")
        self.assertEqual(response.status_code, 200)
        by_hash = {item["hash"]: item for item in response.json()["results"]}

        # Overlay writes the serializer's key...
        self.assertTrue(by_hash[self.movie_public.hash]["is_watchlist"])
        # ...and never the old divergent keys.
        self.assertNotIn("in_watchlist", by_hash[self.movie_public.hash])
        self.assertNotIn("user_progress", by_hash[self.movie_public.hash])
        # Overlay queryset is visibility-filtered: the hidden movie in the
        # user's watchlist is not marked in public mode.
        self.assertFalse(by_hash[self.movie_hidden.hash]["is_watchlist"])

    def test_permission_is_strict_for_superuser_hidden_mode(self):
        def make_request(user, hidden=None):
            query = f"?hidden={hidden}" if hidden is not None else ""
            request = RequestFactory().get(f"/x/{query}")
            request.user = user
            return request

        perm = CanAccessHiddenContent()
        self.assertFalse(
            perm.has_object_permission(
                make_request(self.superuser, "true"), None, self.movie_public
            )
        )
        self.assertTrue(
            perm.has_object_permission(
                make_request(self.superuser, "true"), None, self.movie_hidden
            )
        )
        self.assertFalse(
            perm.has_object_permission(
                make_request(self.regular, "true"), None, self.movie_hidden
            )
        )
        self.assertTrue(
            perm.has_object_permission(
                make_request(self.regular), None, self.movie_public
            )
        )


class NoHiddenHashInPublicPayloadsTests(HiddenMatrixFixtureMixin, TestCase):
    def test_hidden_hashes_never_serialized_for_regular_user(self):
        paths = [
            "/movies/",
            "/episodes/",
            "/contents/",
            "/contents/all/",
            "/contents/recently-added/",
            "/contents/recommended/",
            "/contents/continue-watching/",
            f"/contents/{self.content_pub.hash}/",
            f"/contents/{self.content_pub.hash}/media/",
            f"/contents/{self.content_pub.hash}/media/all/",
            f"/contents/{self.content_pub.hash}/media/recommended/",
            f"/contents/{self.content_pub.hash}/media/continue-watching/",
            f"/media/{self.media_pub.hash}/",
            f"/media/{self.media_pub.hash}/seasons/",
            f"/media/{self.media_pub.hash}/seasons/1/episodes/",
            "/user/playlists/",
        ]
        for path in paths:
            response = self.get(self.regular, path)
            self.assertEqual(response.status_code, 200, path)
            body = json.dumps(response.json())
            for label, hidden_hash in self.hidden_hashes.items():
                self.assertNotIn(hidden_hash, body, f"{label} leaked in {path}")
