"""Local catalogue matching and opt-in editorial tools."""
import hashlib
import json
import re
import unicodedata
from datetime import timedelta

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery, Count, F, FloatField, Q, Value, Window
from django.db.models.functions import RowNumber
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from shared.cache import redis_cache
from shared.media import media_url
from .models import ViewingPreference, CinemaEntry, Episode, Genre, Movie, MovieRevision, Progress, Tag, WatchList
from .views import HOME_FEED_GLOBAL_PLAYLISTS_RESOURCE, invalidate_user_personalized_cache, serialize_home_movie
from .visibility import filter_visible, get_visible_or_404, resolve_hidden_mode


MOODS = {
    "world": ("science fiction", "sci-fi & fantasy", "fantasy", "ficcao", "fantasia", "sci-fi"),
    "love": ("romance", "romantico", "romantica", "amor"),
    "road": ("adventure", "aventura", "western", "viagem", "estrada"),
    "edge": ("thriller", "mystery", "misterio", "suspense", "tensao"),
    "laugh": ("comedy", "comedia", "rir", "leve", "engracado"),
    "action": ("action", "acao", "luta"),
    "fear": ("horror", "terror", "medo"),
    "family": ("family", "familia", "animation", "animacao", "infantil"),
    "drama": ("drama", "chorar"),
    "docs": ("documentary", "documentario"),
}


def interpret(text, clock=None):
    """Local only. Keep constraints independent of the preference ranking."""
    words = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    deadline = re.search(r"\b(?:ate|antes (?:de|das)|by|before)\s*(?:as\s*)?([01]?\d|2[0-3])(?:h|:)([0-5]\d)?(?!\d)", words)
    minutes = 0
    if deadline and (":" in deadline[0] or " as " in deadline[0] or int(deadline[1]) >= 5 or int(deadline[1]) == 0):
        if clock is None:
            current = now().astimezone()
            clock = current.hour * 60 + current.minute
        minutes = max(1, (int(deadline[1]) * 60 + int(deadline[2] or 0) - clock) % 1440)
    else:
        hours = re.search(r"\b(\d{1,2})\s*(?:horas?|hours?|h)\s*(\d{1,2})?", words)
        mins = re.search(r"\b(\d{1,3})\s*(?:min\w*|m)\b", words)
        minutes = int(mins[1]) if mins else 0
        if hours:
            minutes = int(hours[1]) * 60 + int(hours[2] or minutes)
        elif re.search(r"meia hora|half an hour", words):
            minutes = 30
        elif "uma hora" in words or "one hour" in words:
            minutes = 90 if "e meia" in words else 60
    matches, excluded = [], []
    for key, names in MOODS.items():
        for name in names:
            for m in re.finditer(r"\b" + re.escape(name) + r"\b", words):
                prefix = words[:m.start()]
                if re.search(r"(?:\bsem|\bexceto|\bnem|\bmenos|\bnao quero|\bno|\bnot|\bwithout)(?:\s+(?:filmes?|de|nenhum|nada|muito|qualquer|um|uma))*\s+$", prefix):
                    excluded.append(key)
                else:
                    matches.append((m.start(), key))
    languages = {"pt": "portugues|brasileir[ao]", "ko": "corean[ao]|korean", "ja": "japones[ae]?|japanese",
                 "en": "ingles|english", "es": "espanhol|spanish", "fr": "frances[ae]?|french", "it": "italian[ao]"}
    language = next((k for k, terms in languages.items() if re.search(r"\b(" + terms + r")\b", words)), "")
    return dict(
        mood=next((k for _, k in sorted(matches) if k not in excluded), ""),
        exclude=sorted(set(excluded)), minutes=minutes,
        unseen=bool(re.search(r"nunca vi|nao vi|inedit[ao]|unseen|nao assisti|never seen", words)),
        kind="episode" if re.search(r"\b(episodio|episode|capitulo|serie)s?\b", words) else "movie",
        language=language, audio=bool(re.search(r"\b(audio|dublad\w*|dubbed)\b", words)),
        saved=bool(re.search(r"minha lista|watchlist", words)),
        captions=bool(re.search(r"legendad[ao]|com legendas?|subtitled", words)),
        sensitive=bool(re.search(r"sem violencia|sem gore|sem sangue|no violence", words)),
    )


def intent(text):
    parsed = interpret(text)
    return parsed["mood"], parsed["minutes"], parsed["unseen"]


def apply_constraints(qs, plan, request, episode=False):
    prefix = "season__media__" if episode else ""
    prefs = CinemaEntry.objects.filter(owner=request.user, hidden=resolve_hidden_mode(request), category="taste").first()
    if prefs:
        plan["exclude"] = sorted(set(plan["exclude"]) | set(prefs.data.get("avoid", [])))
    for mood in plan["exclude"]:
        condition = Q()
        for name in MOODS.get(mood, ()):
            condition |= Q(**{prefix + "genre__name__iexact": name})
        qs = qs.exclude(condition)
    if plan["language"]:
        lang = plan["language"]
        audio = Q(audio_tracks__language__iexact=lang) | Q(audio_tracks__language__istartswith=lang + "-")
        qs = qs.filter(audio if plan["audio"] else audio | Q(**{prefix + "original_language__iexact": lang}))
    if plan["captions"]:
        qs = qs.filter(subtitle__vtt__gt="")
    if plan["saved"]:
        saved = WatchList.objects.filter(user=request.user)
        if episode:
            qs = qs.filter(Q(pk__in=saved.values("episode_id")) | Q(season__media_id__in=saved.values("media_id")))
        else:
            qs = qs.filter(pk__in=saved.values("movie_id"))
    if plan["sensitive"]:
        # No verified content warnings in legacy metadata. Do not promise safety from keywords alone.
        qs = qs.none()
    key = "episode" if episode else "movie"
    progress = Progress.objects.filter(user=request.user, **{key: OuterRef("pk")}).order_by("-modified_date")
    qs = qs.annotate(played=Coalesce(Subquery(progress.values("time")[:1]), Value(0.0), output_field=FloatField()))
    if plan["minutes"]:
        qs = qs.filter(Q(duration__lte=plan["minutes"] * 60) | Q(
            played__lt=F("duration") * 0.9, duration__lte=F("played") + plan["minutes"] * 60))
    deferred = CinemaEntry.objects.filter(owner=request.user, hidden=resolve_hidden_mode(request),
                                          category="later", updated__gte=now() - timedelta(hours=12))
    return qs.exclude(hash__in=deferred.values("key"))


@api_view(["GET"])
def session(request):
    p = request.query_params
    text = p.get("q", "").strip()[:120]
    try:
        clock = int(p["clock"]) if p.get("clock") else None
        if clock is not None and not 0 <= clock < 1440:
            raise ValueError
    except ValueError:
        return Response({"detail": "Invalid local clock"}, status=400)
    plan = interpret(text, clock)
    descriptive = any(value for key, value in plan.items() if key != "kind") or plan["kind"] == "episode"
    mood, minutes, unseen = plan["mood"] or p.get("mood", ""), plan["minutes"], plan["unseen"]
    plan["kind"] = p.get("kind") or plan["kind"]
    plan["language"] = p.get("language") or plan["language"]
    plan["saved"] |= p.get("saved") == "true"
    if p.get("exclude"):
        plan["exclude"] = sorted(set(plan["exclude"]) | (set(p["exclude"].split(",")) & set(MOODS)))
    plan["audio"] |= p.get("audio") == "true"
    plan["sensitive"] |= p.get("sensitive") == "true"
    plan["captions"] |= p.get("subtitles") == "true"
    try:
        minutes = minutes or int(p.get("minutes", 0))
        page = int(p.get("page", 0))
        if not (0 <= minutes <= 1440 and 0 <= page <= 1000):
            raise ValueError
    except ValueError:
        return Response({"detail": "Invalid time or page"}, status=400)
    unseen = unseen or p.get("unseen") == "true"
    mode = resolve_hidden_mode(request)
    plan.update(minutes=minutes, unseen=unseen, mood=mood)
    if plan["kind"] == "episode":
        episodes = filter_visible(Episode.objects.all(), request).filter(media__gt="", duration__gt=0)
        # Pick a series' next incomplete episode BEFORE filtering duration, never skip ahead.
        seen = Progress.objects.filter(user=request.user, episode__isnull=False, time__gte=F("episode__duration") * 0.9)
        first = episodes.exclude(pk__in=seen.values("episode_id")).order_by().annotate(
            n=Window(RowNumber(), partition_by=[F("season__media_id")], order_by=["season__number", "number", "id"])
        ).filter(n=1).values("id")
        episodes = apply_constraints(episodes.filter(pk__in=first), plan, request, episode=True)
        if unseen:
            episodes = episodes.exclude(id__in=Progress.objects.filter(
                user=request.user, episode__isnull=False, time__gt=0).values("episode_id"))
        if p.get("subtitles") == "true":
            episodes = episodes.filter(subtitle__vtt__gt="")
        if p.get("rated") == "true":
            episodes = episodes.filter(season__media__tmdb_rating__gte=7)
        if text and not descriptive:
            episodes = episodes.filter(Q(title__icontains=text) | Q(season__media__name__icontains=text))
        if mood in MOODS:
            genres = Q()
            for name in MOODS[mood]:
                genres |= Q(season__media__genre__name__iexact=name)
            episodes = episodes.filter(genres)
        # Remove duplicate joins and surface the remaining duration.
        candidates = episodes.order_by().annotate(
            position=Window(RowNumber(), partition_by=[F("season__media_id")],
                            order_by=["season__number", "number", "id"]),
        ).filter(position=1).values("id")
        picks = list(episodes.filter(id__in=candidates).distinct().select_related(
            "season__media").order_by("-date", "-id")[page * 3:page * 3 + 4])
        items = []
        saved = set(WatchList.objects.filter(user=request.user, episode__in=picks).values_list("episode_id", flat=True))
        for episode in picks[:3]:
            show = episode.season.media
            art = episode.cover or show.backdrop or show.cover
            items.append({
                "type": "episode", "hash": episode.hash, "duration": episode.duration - episode.played,
                "title": f"{show.name} · T{episode.season.number} E{episode.number} — {episode.title}",
                "cover": media_url(art.url) if art else None,
                "date": episode.date, "is_watchlist": episode.pk in saved,
            })
        return Response({"intent": plan, "items": items, "more": len(picks) > 3, "minutes": minutes,
                         "mood": mood, "unseen": unseen})
    movies = filter_visible(Movie.objects.all(), request).filter(media__gt="", duration__gt=0)
    history = Progress.objects.filter(user=request.user, movie__isnull=False, time__gt=0)
    if unseen:
        movies = movies.exclude(id__in=history.values("movie_id"))
    movies = apply_constraints(movies, plan, request)
    if p.get("rated") == "true":
        movies = movies.filter(tmdb_rating__gte=7)
    if p.get("subtitles") == "true":
        movies = movies.filter(subtitle__vtt__gt="")
    if p.get("similar"):
        base = get_visible_or_404(Movie, request, hash=p["similar"])
        movies = movies.filter(Q(genre__in=base.genre.all()) | Q(tag__in=base.tag.all())).exclude(id=base.id)
    if mood in MOODS:
        genre = Q()
        for name in MOODS[mood]:
            genre |= Q(genre__name__iexact=name)
        movies = movies.filter(genre) if mode else movies.filter(genre, genre__hidden=False)
    if text and not descriptive:
        movies = movies.filter(
            Q(title__icontains=text) | Q(keywords__icontains=text)
            | Q(tag__name__icontains=text, tag__hidden=mode) | Q(genre__name__icontains=text, genre__hidden=mode)
        )
    # Shrink votes from tiny samples toward the catalogue baseline.
    votes = Coalesce("tmdb_votes", 0)
    quality = (Coalesce("tmdb_rating", 0.0) * votes + 65.0) / (votes + Value(10.0, output_field=FloatField()))
    votes_by_user = ViewingPreference.objects.filter(user=request.user, movie_id=OuterRef("pk"))
    choices = WatchList.objects.filter(user=request.user, movie_id=OuterRef("pk"))
    ranked = movies.exclude(Exists(votes_by_user.filter(rating=-1))).distinct().annotate(
        liked=Exists(votes_by_user.filter(Q(rating=1) | Q(favorite=True))), saved=Exists(choices), quality=quality
    ).order_by(
        "-liked", "-saved", "-quality", F("tmdb_votes").desc(nulls_last=True), "-id")
    picks = list(ranked.prefetch_related("genre", "tag")[page * 3:page * 3 + 4])
    saved = set(WatchList.objects.filter(user=request.user, movie__in=picks).values_list("movie__hash", flat=True))
    return Response({
        "intent": plan,
        "items": [dict(serialize_home_movie(m, watchlist_hashes=saved),
                       duration=m.duration - m.played if m.played < m.duration * .9 else m.duration) for m in picks[:3]],
        "more": len(picks) > 3, "minutes": minutes, "mood": mood, "unseen": unseen,
    })


@api_view(["POST"])
def save_selection(request):
    hashes = request.data.get("hashes")
    if not isinstance(hashes, list) or not 1 <= len(hashes) <= 100 or not all(isinstance(h, str) for h in hashes):
        return Response(status=400)
    with transaction.atomic():
        # A user row serialises concurrent batches without deleting any legacy duplicates.
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        movies = list(filter_visible(Movie.objects.all(), request).filter(hash__in=hashes))
        if len(movies) != len(set(hashes)):
            return Response(status=404)
        saved = set(WatchList.objects.filter(user=request.user, movie__in=movies).values_list("movie_id", flat=True))
        additions = [WatchList(user=request.user, movie=m) for m in movies if m.pk not in saved]
        WatchList.objects.bulk_create(additions)
        transaction.on_commit(lambda: invalidate_user_personalized_cache(request.user.id))
    return Response({"added": len(additions)})


class Curator(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_superuser


class Metadata(serializers.ModelSerializer):
    class Meta:
        model = Movie
        fields = ("title", "tagline", "description", "original_language", "date",
                  "tmdb_rating", "tmdb_votes", "keywords", "bypass_metadata")
        extra_kwargs = {
            "tmdb_rating": {"min_value": 0, "max_value": 10},
            "tmdb_votes": {"min_value": 0},
            "title": {"required": True},
        }


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


@api_view(["GET"])
@permission_classes([Curator])
def studio(request):
    qs = filter_visible(Movie.objects.all(), request)
    issues = {
        "summary": Q(description="") | Q(description__isnull=True),
        "art": Q(backdrop="") | Q(backdrop__isnull=True) | Q(cover="") | Q(cover__isnull=True),
        "rating": Q(tmdb_rating__isnull=True),
        "media": Q(media="") | Q(media__isnull=True) | Q(duration__lte=0),
    }
    counts = qs.aggregate(total=Count("id"), **{k: Count("id", filter=q) for k, q in issues.items()})
    qs = qs.filter(issues.get(request.query_params.get("issue"), Q()))
    q = request.query_params.get("q", "").strip()[:100]
    if q:
        qs = qs.filter(title__icontains=q)
    try:
        page = max(0, min(int(request.query_params.get("page", 0)), 100000))
    except ValueError:
        page = 0
    movies = list(qs.order_by("-created_date", "-id")[page * 24:page * 24 + 25])
    return Response({"counts": counts, "more": len(movies) > 24,
                     "items": [dict(hash=m.hash, title=m.title, date=m.date,
                                    cover=media_url(m.cover.url) if m.cover else None) for m in movies[:24]]})


def snapshot(movie):
    data = dict(Metadata(movie).data)
    # Store stable identifiers rather than names to retain the original relationships.
    for name in ("genre", "tag"):
        data[name] = list(getattr(movie, name).order_by("hash").values_list("hash", flat=True))
    return data


def editor_data(movie):
    fields = snapshot(movie)
    return {"fields": fields, "version": fingerprint(fields), "tmdb": bool(settings.TMDB_API_KEY),
            "names": dict(list(movie.genre.values_list("hash", "name")) + list(movie.tag.values_list("hash", "name"))),
            "history": list(movie.revisions.values("id", "created_at", "before", "after")[:10])}


@api_view(["GET", "POST"])
@permission_classes([Curator])
def edit_movie(request, hash):
    if request.method == "GET":
        return Response(editor_data(get_visible_or_404(Movie, request, hash=hash)))
    with transaction.atomic():
        movie = get_visible_or_404(Movie.objects.select_for_update(), request, hash=hash)
        before = snapshot(movie)
        if request.data.get("version") != fingerprint(before):
            return Response({"detail": "Conflicting changes"}, status=409)
        if "restore" in request.data:
            if type(request.data["restore"]) is not int:
                return Response(status=400)
            revision = get_object_or_404(movie.revisions, id=request.data["restore"])
            data = revision.before
        else:
            data = request.data.get("fields", {})
        serializer = Metadata(movie, data=data, partial=True)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(movie, field, value)
        for name, model in (("genre", Genre), ("tag", Tag)):
            if name not in data or data[name] == before[name]:
                continue
            ids = serializers.ListField(child=serializers.CharField(max_length=36), max_length=300).run_validation(data[name])
            allowed = filter_visible(model.objects.all(), request)
            if "restore" in request.data:
                allowed = model.objects.all()
            else:
                allowed = allowed | model.objects.filter(hash__in=before[name])
            entries = list(allowed.filter(hash__in=ids))
            if len(entries) != len(set(ids)):
                raise serializers.ValidationError({name: "Invalid selection"})
            getattr(movie, name).set(entries)
        after = snapshot(movie)
        if before != after:
            # Keep file ingestion signals out of a metadata-only edit.
            Movie.objects.filter(id=movie.id).update(**serializer.validated_data, modified_date=now())
            revision = MovieRevision.objects.create(movie=movie, editor=request.user, before=before, after=after)
            transaction.on_commit(lambda: redis_cache.set("catalog:revision", revision.id))
            transaction.on_commit(lambda: redis_cache.invalidate_global(HOME_FEED_GLOBAL_PLAYLISTS_RESOURCE))
    return Response(editor_data(movie))


@api_view(["POST"])
@permission_classes([Curator])
def tmdb_preview(request, hash):
    movie = get_visible_or_404(Movie, request, hash=hash)
    if movie.hidden or not settings.TMDB_API_KEY:
        return Response(status=403)
    query = str(request.data.get("query") or movie.title).strip()[:150]
    key = "lume:tmdb:" + fingerprint(query)
    cached = cache.get(key)
    if cached is not None:
        return Response(cached)
    try:
        response = requests.get("https://api.themoviedb.org/3/search/movie",
                                params={"api_key": settings.TMDB_API_KEY, "query": query,
                                        "language": "pt-BR"}, timeout=(3, 6))
        response.raise_for_status()
        results = response.json()["results"]
        options = []
        for match in results[:6]:
            values = dict(title=match["title"], description=match.get("overview"),
                          date=match.get("release_date"), original_language=match.get("original_language"),
                          tmdb_rating=match.get("vote_average"), tmdb_votes=match.get("vote_count"))
            options.append({"id": match["id"], "fields": {k: v for k, v in values.items() if v}})
    except (requests.RequestException, ValueError, TypeError, KeyError):
        return Response({"detail": "TMDB unavailable"}, status=502)
    cache.set(key, options, 3600)
    return Response(options)
