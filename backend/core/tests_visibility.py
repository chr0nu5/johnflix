"""
Unit matrix for core.visibility - the single hidden-mode enforcement path.

Endpoint-level matrix tests live in tests_hidden_matrix.py; this file
proves the module itself implements the exclusive semantics, including
parental-chain checks (Episode -> Season -> Media -> Content).
"""

from django.contrib.auth.models import AnonymousUser, User
from django.http import Http404
from django.test import RequestFactory, TestCase

from core.models import Content, Episode, Media, Movie, Season
from core.visibility import (
    can_reference,
    filter_visible,
    get_visible_or_404,
    is_effectively_hidden,
    is_visible,
    resolve_hidden_mode,
)


class VisibilityFixtureMixin:
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_user(
            "vis-admin", password="x", is_superuser=True
        )
        cls.regular = User.objects.create_user("vis-user", password="x")

        cls.movie_public = Movie.objects.create(title="Public Movie", hidden=False)
        cls.movie_hidden = Movie.objects.create(title="Hidden Movie", hidden=True)

        cls.content_public = Content.objects.create(name="Public Content", hidden=False)
        cls.content_hidden = Content.objects.create(name="Hidden Content", hidden=True)

        cls.media_public = Media.objects.create(
            content=cls.content_public, name="Public Media", hidden=False
        )
        cls.media_hidden = Media.objects.create(
            content=cls.content_public, name="Hidden Media", hidden=True
        )
        cls.media_under_hidden_content = Media.objects.create(
            content=cls.content_hidden, name="Media under hidden content", hidden=False
        )

        cls.season_public = Season.objects.create(
            media=cls.media_public, number=1, hidden=False
        )
        cls.season_hidden = Season.objects.create(
            media=cls.media_public, number=2, hidden=True
        )
        cls.season_under_hidden_media = Season.objects.create(
            media=cls.media_hidden, number=1, hidden=False
        )

        cls.ep_public = Episode.objects.create(
            season=cls.season_public, number=1, title="Fully public ep", hidden=False
        )
        cls.ep_hidden_flag = Episode.objects.create(
            season=cls.season_public, number=2, title="Own-flag hidden ep", hidden=True
        )
        cls.ep_under_hidden_season = Episode.objects.create(
            season=cls.season_hidden, number=1, title="Ep under hidden season",
            hidden=False,
        )
        cls.ep_under_hidden_media = Episode.objects.create(
            season=cls.season_under_hidden_media, number=1,
            title="Ep under hidden media", hidden=False,
        )

    def make_request(self, user, hidden=None):
        query = f"?hidden={hidden}" if hidden is not None else ""
        request = RequestFactory().get(f"/x/{query}")
        request.user = user
        return request


class ResolveHiddenModeTests(VisibilityFixtureMixin, TestCase):
    def test_anonymous_never_hidden(self):
        request = self.make_request(AnonymousUser(), hidden="true")
        self.assertFalse(resolve_hidden_mode(request))

    def test_regular_user_never_hidden(self):
        request = self.make_request(self.regular, hidden="true")
        self.assertFalse(resolve_hidden_mode(request))

    def test_superuser_requires_explicit_param(self):
        self.assertFalse(resolve_hidden_mode(self.make_request(self.superuser)))
        self.assertFalse(
            resolve_hidden_mode(self.make_request(self.superuser, hidden="false"))
        )

    def test_superuser_truthy_variants(self):
        for raw in ("true", "1", "yes", "on", "True"):
            request = self.make_request(self.superuser, hidden=raw)
            self.assertTrue(resolve_hidden_mode(request), raw)


class EffectiveHiddenTests(VisibilityFixtureMixin, TestCase):
    def test_own_flag(self):
        self.assertFalse(is_effectively_hidden(self.movie_public))
        self.assertTrue(is_effectively_hidden(self.movie_hidden))

    def test_chain_flags(self):
        self.assertTrue(is_effectively_hidden(self.ep_under_hidden_season))
        self.assertTrue(is_effectively_hidden(self.ep_under_hidden_media))
        self.assertTrue(is_effectively_hidden(self.season_under_hidden_media))
        self.assertTrue(is_effectively_hidden(self.media_under_hidden_content))
        self.assertFalse(is_effectively_hidden(self.ep_public))


class FilterVisibleTests(VisibilityFixtureMixin, TestCase):
    def test_movies_public_mode(self):
        visible = filter_visible(Movie.objects.all(), hidden_mode=False)
        self.assertIn(self.movie_public, visible)
        self.assertNotIn(self.movie_hidden, visible)

    def test_movies_hidden_mode_is_exclusive(self):
        visible = filter_visible(Movie.objects.all(), hidden_mode=True)
        self.assertIn(self.movie_hidden, visible)
        self.assertNotIn(self.movie_public, visible)

    def test_episodes_public_mode_requires_public_chain(self):
        visible = filter_visible(Episode.objects.all(), hidden_mode=False)
        self.assertEqual(list(visible), [self.ep_public])

    def test_episodes_hidden_mode_includes_chain_hidden(self):
        visible = set(filter_visible(Episode.objects.all(), hidden_mode=True))
        self.assertEqual(
            visible,
            {
                self.ep_hidden_flag,
                self.ep_under_hidden_season,
                self.ep_under_hidden_media,
            },
        )

    def test_media_chain(self):
        public = set(filter_visible(Media.objects.all(), hidden_mode=False))
        self.assertEqual(public, {self.media_public})
        hidden = set(filter_visible(Media.objects.all(), hidden_mode=True))
        self.assertEqual(hidden, {self.media_hidden, self.media_under_hidden_content})

    def test_request_based_mode(self):
        request = self.make_request(self.regular, hidden="true")
        visible = filter_visible(Movie.objects.all(), request=request)
        self.assertNotIn(self.movie_hidden, visible)


class GetVisibleOr404Tests(VisibilityFixtureMixin, TestCase):
    def test_regular_user_gets_404_for_hidden(self):
        request = self.make_request(self.regular, hidden="true")
        with self.assertRaises(Http404):
            get_visible_or_404(Movie, request, hash=self.movie_hidden.hash)

    def test_superuser_hidden_mode_gets_hidden(self):
        request = self.make_request(self.superuser, hidden="true")
        obj = get_visible_or_404(Movie, request, hash=self.movie_hidden.hash)
        self.assertEqual(obj, self.movie_hidden)

    def test_superuser_hidden_mode_404_for_public(self):
        request = self.make_request(self.superuser, hidden="true")
        with self.assertRaises(Http404):
            get_visible_or_404(Movie, request, hash=self.movie_public.hash)

    def test_missing_and_invisible_are_identical_404(self):
        request = self.make_request(self.regular)
        with self.assertRaises(Http404):
            get_visible_or_404(Movie, request, hash="no-such-hash")
        with self.assertRaises(Http404):
            get_visible_or_404(Movie, request, hash=self.movie_hidden.hash)

    def test_chain_enforced_on_detail(self):
        request = self.make_request(self.regular)
        with self.assertRaises(Http404):
            get_visible_or_404(Episode, request, hash=self.ep_under_hidden_media.hash)


class CanReferenceTests(VisibilityFixtureMixin, TestCase):
    def test_regular_user_public_only(self):
        self.assertTrue(can_reference(self.movie_public, self.regular))
        self.assertFalse(can_reference(self.movie_hidden, self.regular))
        self.assertFalse(can_reference(self.ep_under_hidden_media, self.regular))

    def test_superuser_anything(self):
        self.assertTrue(can_reference(self.movie_hidden, self.superuser))
        self.assertTrue(can_reference(self.ep_under_hidden_media, self.superuser))

    def test_anonymous_public_only(self):
        self.assertTrue(can_reference(self.movie_public, AnonymousUser()))
        self.assertFalse(can_reference(self.movie_hidden, AnonymousUser()))


class IsVisibleTests(VisibilityFixtureMixin, TestCase):
    def test_exclusive_semantics(self):
        self.assertTrue(is_visible(self.movie_public, hidden_mode=False))
        self.assertFalse(is_visible(self.movie_public, hidden_mode=True))
        self.assertTrue(is_visible(self.movie_hidden, hidden_mode=True))
        self.assertFalse(is_visible(self.movie_hidden, hidden_mode=False))
