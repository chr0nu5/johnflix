from types import SimpleNamespace

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from agent.budget import BudgetExceeded, cost, reserve, settle, status
from .lume import interpret
from .models import Subtitle, Genre, Progress, Movie, Dialogue, PlaybackSample, CinemaRoom
from .test_mixins import CacheTestMixin


class ReleaseTests(CacheTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.a = User.objects.create_superuser("studio", email="studio@example.org")
        self.b = User.objects.create_user("viewer")
        self.client = APIClient()
        self.client.force_authenticate(self.a)
        self.short = Movie.objects.create(title="Short", duration=200, media="intro.mp4")
        self.one = Movie.objects.create(title="One", duration=3300, media="one.mp4")
        self.two = Movie.objects.create(title="Two", duration=3150, media="two.mp4")
        self.secret = Movie.objects.create(title="Other", duration=120, media="secret.mp4", hidden=True)
        self.base = {"version": 1, "title": "Festival", "minutes": 60}
        self.url = "/studio/catalog/movie/" + self.one.hash + "/"

    def post(self, section, **data):
        return self.client.post(f"/cinema/{section}/", data, format="json")

    def test_programme_exchange_and_isolation(self):
        one = self.post("programme", recipe=self.base).data
        two = self.post("programme", recipe=self.base, offset=1).data
        self.assertEqual(one["items"][0], two["items"][0])
        self.assertNotEqual(one["items"][1], two["items"][1])
        self.assertLessEqual(one["total"], 3600)
        self.assertFalse(self.post("programme", recipe={**self.base, "required": "Other"}).data["items"])
        other = self.post("programme", recipe=self.base, hidden=True).data
        self.assertEqual([item["hash"] for item in other["items"]], [self.secret.hash])
        self.assertEqual(self.post("programme", recipe={**self.base, "source": "file"}).status_code, 400)
        self.assertEqual(
            self.post("diary", category="ticket", recipe=self.base, hashes=[self.secret.hash]).status_code,
            404,
        )
        self.assertEqual(self.post("programme", recipe={**self.base, "minutes": -5}).status_code, 400)

    def test_remaining_time_and_exclusions(self):
        Progress.objects.create(user=self.a, movie=self.one, time=2900)
        spec = dict(self.base, required="One", minutes=8)
        result = self.post("programme", recipe=spec).data
        self.assertEqual(result["total"], 400)
        self.assertFalse(self.post("programme", recipe={**spec, "unseen": True}).data["items"])
        self.one.genre.add(Genre.objects.create(name="Horror"))
        self.post("diary", category="taste", avoid=["fear"])
        self.assertFalse(self.post("programme", recipe=spec).data["items"])
        self.client.force_authenticate(self.b)
        self.assertFalse(self.client.get("/cinema/diary/").data["entries"])

    def test_ballot_is_private_and_final(self):
        url = self.post("room", action="duo").data["code"]
        self.assertEqual(
            self.post("room", action="vote", code=url, hashes=[self.secret.hash]).status_code, 400
        )
        self.post("room", action="vote", code=url, hashes=[self.one.hash, self.two.hash])
        self.client.force_authenticate(self.b)
        self.assertEqual(self.post("room", action="poll", code=url).status_code, 404)
        ballot = self.post("room", action="join", code=url).data
        self.assertFalse(ballot["voted"])
        self.assertEqual(len(ballot["items"]), 3)
        result = self.post("room", action="vote", code=url, hashes=[self.short.hash, self.one.hash]).data
        self.assertEqual([x["hash"] for x in result["items"]], [self.one.hash])
        self.assertEqual(self.post("room", action="vote", code=url, hashes=[self.two.hash]).status_code, 409)

    def test_tv_requires_same_user_and_single_confirmation(self):
        self.assertEqual(self.post("room", action="tv", hidden=True).status_code, 404)
        code = self.post("room", action="tv").data["code"]
        self.client.force_authenticate(self.b)
        self.assertEqual(self.post("room", action="send", code=code, hashes=[self.one.hash]).status_code, 404)
        self.client.force_authenticate(self.a)
        self.assertEqual(
            self.post("room", action="send", code=code, hashes=[self.secret.hash]).status_code, 404
        )
        self.post("room", action="send", code=code, hashes=[self.one.hash])
        self.assertEqual(
            self.post("room", action="accept", code=code).data["items"][0]["hash"], self.one.hash
        )
        self.assertFalse(CinemaRoom.objects.filter(code=code).exists())

    def test_edit_history_privileges_and_bulk(self):
        rev = self.client.get(self.url).data["version"]
        edit = {"version": rev, "fields": {"title": "Changed"}}
        edited = self.client.post(self.url, edit, format="json")
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(self.client.post(self.url, edit, format="json").status_code, 409)
        restored = self.client.post(
            self.url,
            {"version": edited.data["version"], "restore": edited.data["history"][0]["id"]},
            format="json",
        )
        self.assertEqual(restored.data["title"], "One")
        genre = Genre.objects.create(name="Family")
        batch = {"field": "genre", "hashes": [self.one.hash, self.two.hash], "target": genre.hash}
        self.assertEqual(
            self.client.post("/studio/catalog/movie/batch/", batch, format="json").status_code, 200
        )
        self.assertEqual(Movie.objects.filter(genre=genre).count(), 2)
        self.client.force_authenticate(self.b)
        for route in (self.url, "/studio/operations/", "/studio/catalog/movie/"):
            self.assertEqual(self.client.get(route).status_code, 403)

    def test_search_recap_and_measurement(self):
        self.one.subtitle = Subtitle.objects.create(language="en", label="English", vtt="hello.vtt")
        self.one.save()
        for start in (30, 80):
            Dialogue.objects.create(
                kind="movie",
                content_hash=self.one.hash,
                start=start,
                end=start + 5,
                text="hello",
                track="vtt:" + str(self.one.subtitle_id),
                language="en",
            )
        Progress.objects.create(user=self.a, movie=self.one, time=50)
        hits = self.client.get("/cinema/scenes/", {"hash": self.one.hash, "until": 99}).data
        self.assertEqual(len(hits["items"]), 1)
        self.assertEqual(
            self.post("quality", hash=self.one.hash, startup_ms=100, played_ms=320000).status_code, 204
        )
        self.assertEqual(PlaybackSample.objects.count(), 1)
        self.assertEqual(self.post("quality", hash=self.secret.hash).status_code, 404)
        self.assertEqual(self.client.get("/studio/operations/").data["metrics"][0]["p95"], 100)

    @override_settings(AGENT_RATES="0.125,0.01,0.5", AGENT_MONTHLY_USD="0.001", AGENT_MAX_OUTPUT=540)
    def test_budget_reservation_cache_and_reconciliation(self):
        self.assertEqual(cost(1000, 500, 5), 70)
        hold = reserve({})
        with self.assertRaises(BudgetExceeded):
            reserve({})
        settle(hold, SimpleNamespace(prompt_tokens=100, completion_tokens=10))
        self.assertEqual(status()["pending_usd"], 0)
        self.assertEqual(status()["estimated_usd"], 0.000018)
        settle(reserve({}), None)
        with self.assertRaises(BudgetExceeded):
            reserve({})

    def test_constraints(self):
        cases = [
            ("até 22h30", "minutes", 90),
            ("by 22:30", "minutes", 90),
            ("1h30", "minutes", 90),
            ("até 1h30", "minutes", 90),
            ("meia hora", "minutes", 30),
            ("half an hour", "minutes", 30),
            ("uma hora e meia", "minutes", 90),
            ("one hour", "minutes", 60),
            ("1 hour 20 minutes", "minutes", 80),
            ("sem terror", "exclude", ["fear"]),
            ("sem ação", "exclude", ["action"]),
            ("no horror", "exclude", ["fear"]),
            ("without drama", "exclude", ["drama"]),
            ("quero romance sem terror", "mood", "love"),
            ("comedy without horror", "mood", "laugh"),
            ("episódios", "kind", "episode"),
            ("episode", "kind", "episode"),
            ("filme", "kind", "movie"),
            ("com legendas", "captions", True),
            ("subtitled", "captions", True),
            ("sem violência", "sensitive", True),
            ("no violence", "sensitive", True),
            ("nunca vi", "unseen", True),
            ("unseen", "unseen", True),
            ("minha lista", "saved", True),
            ("watchlist", "saved", True),
            ("dublado em português", "audio", True),
            ("dubbed in English", "language", "en"),
            ("filme coreano", "language", "ko"),
            ("japanese animation", "language", "ja"),
            ("filme em francês", "language", "fr"),
            ("suspense de 95 minutos", "minutes", 95),
        ]
        for text, field, value in cases:
            with self.subTest(text=text):
                self.assertEqual(interpret(text, 1260)[field], value)
