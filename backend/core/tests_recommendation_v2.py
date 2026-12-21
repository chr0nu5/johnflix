from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from core.models import Genre, Movie, Playlist, Progress, UserInteractionSignal
from core.recommendation import RecommendationEngine
from core.test_mixins import CacheTestMixin
from core.views import _select_home_hero, _select_home_recommendations


class RecommendationV2EndpointsTestCase(CacheTestMixin, TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="recouser", password="testpass123"
        )
        self.client.force_authenticate(user=self.user)

        self.genre_action = Genre.objects.create(name="Action", hidden=False)
        self.genre_drama = Genre.objects.create(name="Drama", hidden=False)

        self.movies = []
        for idx in range(1, 7):
            movie = Movie.objects.create(
                title=f"Movie {idx}",
                duration=5400,
                hidden=False,
                views=idx * 10,
                description=f"Description {idx}",
                date=timezone.now().date(),
            )
            if idx % 2 == 0:
                movie.genre.add(self.genre_action)
            else:
                movie.genre.add(self.genre_drama)
            self.movies.append(movie)

        # Seed user history so recommendations are personalized.
        Progress.objects.create(user=self.user, movie=self.movies[0], time=1200)

    def test_home_feed_returns_rails_payload(self):
        response = self.client.get(reverse("home_feed"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["version"], "v3")
        self.assertIn("hero", response.data)
        self.assertIn("rails", response.data)
        self.assertIn("recently_added", response.data["rails"])
        self.assertIn("continue_watching", response.data["rails"])
        self.assertIn("recommended", response.data["rails"])
        self.assertIn("playlists", response.data["rails"])

    def test_movies_recommended_includes_reason_tags(self):
        response = self.client.get(reverse("movies_recommended"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        if response.data:
            first = response.data[0]
            self.assertIn("reason", first)
            self.assertIn("reason_tag", first)

    def test_movies_recently_added_is_dynamic_with_reasons(self):
        response = self.client.get(reverse("movies_recently_added"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        if response.data:
            first = response.data[0]
            self.assertIn("reason", first)
            self.assertIn("reason_tag", first)

    def test_save_progress_creates_interaction_signal(self):
        movie = self.movies[1]
        response = self.client.post(
            reverse("save_progress"),
            {
                "hash": movie.hash,
                "time": 1800,
                "volume": 0.9,
                "speed": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        signal = UserInteractionSignal.objects.filter(
            user=self.user, movie=movie
        ).first()
        self.assertIsNotNone(signal)
        self.assertIn(signal.signal_type, ["watch_progress", "watch_completed"])

    def test_home_does_not_duplicate_a_playlist_discovery_collection(self):
        playlist = Playlist.objects.create(
            name="Staff Picks", user=None, hidden=False
        )
        playlist.movies.add(*self.movies[:3])
        collection_id = f"collection:pl-{playlist.hash}"

        with self.settings(CACHE_ENABLED=False):
            response = self.client.get(reverse("home_feed"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        extra_ids = {rail["id"] for rail in response.data.get("extra_rails", [])}
        playlist_hashes = {
            item["hash"] for item in response.data["rails"]["playlists"]
        }
        self.assertIn(collection_id, extra_ids)
        self.assertNotIn(playlist.hash, playlist_hashes)


class HomeRotationTests(TestCase):
    def _item(self, index):
        return {
            "hash": f"movie-{index}",
            "title": f"Movie {index}",
            "cover": f"https://media.test/{index}.jpg",
        }

    def test_hero_is_stable_in_slot_and_changes_in_next_slot(self):
        recent = [self._item(index) for index in range(5)]
        recommended = [self._item(index) for index in range(5, 10)]

        first = _select_home_hero(
            recent, recommended, user_id=7, rotation_slot=100
        )
        repeated = _select_home_hero(
            recent, recommended, user_id=7, rotation_slot=100
        )
        next_slot = _select_home_hero(
            recent, recommended, user_id=7, rotation_slot=101
        )

        self.assertEqual(first["hash"], repeated["hash"])
        self.assertNotEqual(first["hash"], next_slot["hash"])

    def test_home_recommendations_keep_anchors_and_rotate_exploration(self):
        items = [self._item(index) for index in range(30)]
        first = _select_home_recommendations(
            items, limit=10, user_id=7, rotation_slot=100
        )
        anchor_hashes = {item["hash"] for item in items[:3]}
        self.assertTrue(anchor_hashes.issubset({item["hash"] for item in first}))

        changed = any(
            [item["hash"] for item in first]
            != [
                item["hash"]
                for item in _select_home_recommendations(
                    items, limit=10, user_id=7, rotation_slot=slot
                )
            ]
            for slot in range(101, 110)
        )
        self.assertTrue(changed)


class RecentlyAddedFreshnessContractTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("fresh-user", password="x")
        action = Genre.objects.create(name="Action", hidden=False)
        drama = Genre.objects.create(name="Drama", hidden=False)

        history = Movie.objects.create(title="Watched Action", hidden=False)
        history.genre.add(action)
        Progress.objects.create(user=self.user, movie=history, time=60)

        self.old_match = Movie.objects.create(title="Old Match", hidden=False)
        self.old_match.genre.add(action)
        self.second_newest = Movie.objects.create(
            title="Second Newest", hidden=False
        )
        self.second_newest.genre.add(drama)
        self.newest = Movie.objects.create(title="Newest", hidden=False)
        self.newest.genre.add(drama)

        now = timezone.now()
        Movie.objects.filter(pk=history.pk).update(
            created_date=now - timedelta(days=120)
        )
        Movie.objects.filter(pk=self.old_match.pk).update(
            created_date=now - timedelta(days=60)
        )
        Movie.objects.filter(pk=self.second_newest.pk).update(
            created_date=now - timedelta(days=1)
        )

    def test_affinity_cannot_bury_the_newest_imports(self):
        items = RecommendationEngine(self.user, limit=4).get_dynamic_recently_added(
            limit=4
        )
        hashes = [item["movie"].hash for item in items]

        self.assertEqual(hashes[:2], [self.newest.hash, self.second_newest.hash])
        self.assertNotIn(self.old_match.hash, hashes[:2])


class RecommendationSignalAffinityTestCase(CacheTestMixin, TestCase):
    """Reco v2: the engine reads UserInteractionSignal (signal_affinity term)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="signaluser", password="testpass123"
        )
        self.genre_action = Genre.objects.create(name="Action", hidden=False)
        self.genre_drama = Genre.objects.create(name="Drama", hidden=False)

        def make_movie(title, genre):
            movie = Movie.objects.create(
                title=title,
                duration=5400,
                hidden=False,
                views=0,
                description=title,
                date=timezone.now().date(),
            )
            movie.genre.add(genre)
            return movie

        # Two identical movies per genre so we can compare unsignaled
        # "twins" and isolate the genre-affinity effect.
        self.action_a = make_movie("Action A", self.genre_action)
        self.action_b = make_movie("Action B", self.genre_action)
        self.drama_a = make_movie("Drama A", self.genre_drama)
        self.drama_b = make_movie("Drama B", self.genre_drama)

    def _ranked_scores(self):
        engine = RecommendationEngine(self.user, limit=10)
        ranked = engine.get_ranked_recommendations()
        scores = {item["movie"].id: item["score"] for item in ranked}
        tags = {item["movie"].id: item["reason_tag"] for item in ranked}
        order = [item["movie"].id for item in ranked]
        return ranked, scores, tags, order

    def test_deck_like_boosts_same_genre_movies(self):
        UserInteractionSignal.objects.create(
            user=self.user, movie=self.action_a, signal_type="deck_like"
        )

        ranked, scores, tags, _ = self._ranked_scores()

        # The unsignaled action twin outranks both drama movies.
        self.assertGreater(scores[self.action_b.id], scores[self.drama_a.id])
        self.assertGreater(scores[self.action_b.id], scores[self.drama_b.id])
        self.assertEqual(tags[self.action_b.id], "because_you_liked")

    def test_deck_skip_pushes_movie_down(self):
        UserInteractionSignal.objects.create(
            user=self.user, movie=self.action_a, signal_type="deck_skip"
        )

        ranked, scores, _, order = self._ranked_scores()

        # Direct penalty: the skipped movie ranks below its genre twin
        # (which only carries the genre-level negative affinity).
        self.assertLess(scores[self.action_a.id], scores[self.action_b.id])
        self.assertLess(scores[self.action_a.id], scores[self.drama_a.id])
        self.assertEqual(order[-1], self.action_a.id)

    def test_signal_decay_older_signals_count_less(self):
        old_like = UserInteractionSignal.objects.create(
            user=self.user, movie=self.drama_a, signal_type="deck_like"
        )
        new_like = UserInteractionSignal.objects.create(
            user=self.user, movie=self.action_a, signal_type="deck_like"
        )
        UserInteractionSignal.objects.filter(pk=old_like.pk).update(
            created_date=timezone.now() - timedelta(days=90)
        )
        UserInteractionSignal.objects.filter(pk=new_like.pk).update(
            created_date=timezone.now() - timedelta(days=1)
        )

        ranked, scores, _, _ = self._ranked_scores()

        # The 1-day-old like (Action) must dominate the 90-day-old like
        # (Drama) despite Drama's slight freshness advantage.
        self.assertGreater(scores[self.action_b.id], scores[self.drama_b.id])

    def test_user_without_signals_matches_neutral_ranking(self):
        Progress.objects.create(user=self.user, movie=self.drama_a, time=1200)

        ranked, scores, tags, _ = self._ranked_scores()

        # No 'because_you_liked' without signals.
        self.assertNotIn("because_you_liked", set(tags.values()))
        # Watched movie is excluded, as before.
        self.assertNotIn(self.drama_a.id, scores)
        # Content term still favors the same-genre twin over other genres.
        self.assertGreater(scores[self.drama_b.id], scores[self.action_a.id])
        # Renormalized weights stay ~equal to the legacy formula
        # (content 0.30 + fresh ~0.175 for the top content match).
        self.assertAlmostEqual(scores[self.drama_b.id], 0.475, delta=0.02)

    def test_dynamic_recently_added_uses_signals(self):
        UserInteractionSignal.objects.create(
            user=self.user, movie=self.action_a, signal_type="deck_like"
        )

        engine = RecommendationEngine(self.user, limit=10)
        items = engine.get_dynamic_recently_added(limit=10)
        scores = {item["movie"].id: item["score"] for item in items}

        self.assertGreater(scores[self.action_b.id], scores[self.drama_b.id])
        for item in items:
            self.assertIn("reason", item)
            self.assertIn("reason_tag", item)
