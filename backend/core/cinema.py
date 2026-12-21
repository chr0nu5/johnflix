"""A portable programme contains rules only. Resolve every selection in the caller's scope."""

import math
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q, Count, Sum, Exists, OuterRef, Value, CharField
from django.db.models.functions import Cast, Concat, Coalesce
from django.db.models import Subquery, FloatField
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from shared.media import media_url
from .models import (
    Movie,
    Episode,
    Progress,
    WatchList,
    CinemaEntry,
    CinemaRoom,
    PlaybackSample,
    Dialogue,
    ViewingPreference,
)
from .lume import MOODS, apply_constraints, interpret
from .visibility import resolve_hidden_mode, filter_visible, get_visible_or_404


def limited(value, minimum=1, maximum=180):
    return serializers.IntegerField(min_value=minimum, max_value=maximum).run_validation(value)


def entries(request):
    return CinemaEntry.objects.filter(owner=request.user, hidden=resolve_hidden_mode(request))


def source(request, model=Movie):
    return filter_visible(model.objects.filter(media__gt="", duration__gt=0), request)


def lookup(request, key):
    film = source(request).filter(hash=key).first()
    return film or get_object_or_404(source(request, Episode).select_related("season__media"), hash=key)


def card(obj):
    episode = isinstance(obj, Episode)
    show = obj.season.media if episode else None
    image = obj.cover or (show.cover if episode else obj.backdrop)
    backdrop = (show.backdrop if episode else obj.backdrop) or image
    resume = max(0, getattr(obj, "played", 0))
    if resume >= obj.duration * 0.9:
        resume = 0
    return dict(
        hash=obj.hash,
        title=f"{show.name} · T{obj.season.number} E{obj.number}" if show else obj.title,
        cover=media_url(image.url) if image else "",
        backdrop=media_url(backdrop.url) if backdrop else "",
        duration=math.ceil(max(0, obj.duration - resume)),
        resume=resume,
        type="episode" if episode else "movie",
        year=obj.date.year if obj.date else None,
    )


def resolve(request, hashes):
    found = {}
    for model in (Movie, Episode):
        key = "movie" if model is Movie else "episode"
        progress = Progress.objects.filter(user=request.user, **{key: OuterRef("pk")}).order_by(
            "-modified_date"
        )
        qs = (
            source(request, model)
            .filter(hash__in=hashes)
            .annotate(
                played=Coalesce(Subquery(progress.values("time")[:1]), Value(0.0), output_field=FloatField())
            )
        )
        if model == Episode:
            qs = qs.select_related("season__media")
        found.update({row.hash: card(row) for row in qs})
    return [found[k] for k in hashes if k in found]


class Recipe(serializers.Serializer):
    version = serializers.ChoiceField(choices=[1])
    title = serializers.CharField(max_length=64)
    note = serializers.CharField(max_length=150, allow_blank=True, default="")
    author = serializers.CharField(max_length=48, allow_blank=True, default="")
    mood = serializers.ChoiceField(choices=["", *MOODS], default="")
    exclude = serializers.ListField(
        child=serializers.ChoiceField(choices=list(MOODS)), max_length=10, default=list
    )
    opening = serializers.ChoiceField(choices=["short", "episode", "none"], default="short")
    minutes = serializers.IntegerField(min_value=5, max_value=360)
    unseen = serializers.BooleanField(default=False)
    required = serializers.CharField(max_length=120, default="", allow_blank=True)

    def validate(self, data):
        if set(self.initial_data) - set(self.fields):
            raise serializers.ValidationError("Unknown recipe fields")
        if data["mood"] in data["exclude"]:
            raise serializers.ValidationError("Conflicting genres")
        return data


def recipe(payload):
    form = Recipe(data=payload)
    form.is_valid(raise_exception=True)
    return form.validated_data


def genre_match(key, prefix=""):
    condition = Q()
    for name in MOODS.get(key, ()):
        condition |= Q(**{prefix + "genre__name__iexact": name})
    return condition


def candidate_pool(request, spec):
    plan = interpret("")
    plan.update(minutes=spec["minutes"], exclude=spec["exclude"])
    pool = apply_constraints(source(request), plan, request)
    if spec["unseen"]:
        pool = pool.filter(played=0)
    dislikes = ViewingPreference.objects.filter(user=request.user, rating=-1, movie__isnull=False)
    return pool.exclude(pk__in=dislikes.values("movie_id")).distinct()


@api_view(["POST"])
def programme(request):
    spec = recipe(request.data.get("recipe"))
    offset = limited(request.data.get("offset", 0), 0, 9999)
    pool = candidate_pool(request, spec)
    budget = spec["minutes"] * 60
    opening = None
    openings = []
    opening_limit = min(budget // 2, 1800)
    if spec["opening"] == "episode":
        plan = interpret("")
        plan["exclude"] = spec["exclude"]
        episodes = (
            apply_constraints(source(request, Episode), plan, request, episode=True)
            .filter(number=1, season__number=1, duration__lte=opening_limit, played=0)
            .select_related("season__media")
            .order_by("-date", "pk")
        )
        openings = list(episodes[:12])
    if spec["opening"] == "short":
        openings = list(
            pool.filter(duration__lte=opening_limit, played=0).order_by("-tmdb_rating", "pk")[:12]
        )
    if openings:
        opening = openings[limited(request.data.get("intro", 0), 0, 9999) % len(openings)]
    main = pool.filter(duration__gt=opening_limit)
    if spec["required"]:
        main = pool.filter(title__iexact=spec["required"])
    if spec["mood"]:
        main = main.filter(genre_match(spec["mood"]))
    # Favour one saved discovery, then highly rated titles. Rotate only when asked.
    saved = WatchList.objects.filter(user=request.user, movie__isnull=False)

    main = main.annotate(saved=Exists(saved.filter(movie_id=OuterRef("pk")))).order_by(
        "-saved", F("tmdb_rating").desc(nulls_last=True), "-tmdb_votes", "pk"
    )

    def choices(left):
        return list(
            main.filter(
                Q(duration__lte=left) | Q(played__lt=F("duration") * 0.9, duration__lte=left + F("played"))
            )[:32]
        )

    picks = choices(budget - math.ceil(opening.duration)) if opening else choices(budget)
    if not picks and opening:
        picks = choices(budget)
        if picks:
            opening = None
    if not picks and not spec["required"]:
        main = pool.filter(genre_match(spec["mood"])).order_by("pk")
        if opening:
            main = main.exclude(hash=opening.hash)
            picks = choices(budget - math.ceil(opening.duration))
        if not picks:
            opening = None
            main = pool.filter(genre_match(spec["mood"])).order_by("pk")
            picks = choices(budget)
    result = []
    if picks:
        target = picks[offset % len(picks)]
        if opening and opening.hash != target.hash:
            result.append(card(opening))
        item = card(target)
        item["saved"] = getattr(target, "saved", False)
        result.append(item)
    return Response(
        dict(
            items=result,
            options=len(picks),
            openings=len(openings),
            recipe=spec,
            total=sum(i["duration"] for i in result),
        )
    )


@api_view(["GET", "POST"])
def diary(request):
    qs = entries(request)
    if request.method == "POST":
        kind = serializers.ChoiceField(choices=["ticket", "note", "taste", "later", "recipe"]).run_validation(
            request.data.get("category")
        )
        key = str(request.data.get("key") or "")[:64]
        if request.data.get("remove") is True:
            qs.filter(category=kind, key=key).delete()
            return Response({"removed": True})
        if kind in ("note", "later"):
            obj = lookup(request, key)
            data = {
                "text": serializers.CharField(allow_blank=True, max_length=1200).run_validation(
                    request.data.get("text", "")
                )
            }
        elif kind == "taste":
            key = "preferences"
            data = {
                "avoid": serializers.ListField(
                    child=serializers.ChoiceField(choices=list(MOODS)), max_length=10
                ).run_validation(request.data.get("avoid", []))
            }
        else:
            spec = recipe(request.data.get("recipe"))
            key = secrets.token_hex(12)
            data = {"recipe": spec}
            if kind == "ticket":
                hashes = serializers.ListField(
                    child=serializers.CharField(max_length=36), min_length=1, max_length=2
                ).run_validation(request.data.get("hashes"))
                if len(resolve(request, hashes)) != len(hashes):
                    raise Http404
                data["hashes"] = hashes
        CinemaEntry.objects.update_or_create(
            owner=request.user,
            hidden=resolve_hidden_mode(request),
            category=kind,
            key=key,
            defaults={"data": data},
        )
        return Response({"saved": key})
    if request.query_params.get("key"):
        qs = qs.filter(key=request.query_params["key"])
    rows = list(qs.exclude(category="later").order_by("-updated")[:120])
    keys = [k for row in rows for k in row.data.get("hashes", [row.key] if row.category == "note" else [])]
    found = {row["hash"]: row for row in resolve(request, keys)}
    result = []
    for row in rows:
        ids = row.data.get("hashes", [row.key] if row.category == "note" else [])
        if all(k in found for k in ids):
            result.append(
                dict(
                    category=row.category,
                    key=row.key,
                    data=row.data,
                    items=[found[k] for k in ids],
                    updated=row.updated,
                )
            )
    year = limited(request.query_params.get("year", now().year), 1900, 2200)
    stats = {}
    for field, model in (("movie", Movie), ("episode", Episode)):
        history = Progress.objects.filter(
            user=request.user,
            modified_date__year=year,
            time__gt=0,
            **{field + "__in": source(request, model)},
        )
        stats[field] = history.aggregate(
            started=Count("pk"),
            completed=Count("pk", filter=Q(time__gte=F(field + "__duration") * 0.90)),
            seconds=Sum("time"),
        )
    return Response({"entries": result, "stats": stats, "year": year})


@api_view(["GET"])
def scenes(request):
    text = request.query_params.get("q", "").strip()[:120]
    key = request.query_params.get("hash")

    # Re-check both visibility and the current subtitle link on every read.
    def linked(model):
        visible = source(request, model).filter(hash=OuterRef("content_hash"))
        attached = (
            visible.filter(subtitle__vtt__gt="")
            .annotate(ref=Concat(Value("vtt:"), Cast("subtitle_id", output_field=CharField())))
            .filter(ref=OuterRef("track"))
        )
        generated = (
            visible.filter(ai_subtitle_tracks__status="completed")
            .annotate(ref=Concat(Value("ai:"), Cast("ai_subtitle_tracks__id", output_field=CharField())))
            .filter(ref=OuterRef("track"))
        )
        return Exists(attached) | Exists(generated)

    tracks = Dialogue.objects.filter(Q(kind="movie") & linked(Movie) | Q(kind="episode") & linked(Episode))
    if key:
        obj = lookup(request, key)
        tracks = tracks.filter(content_hash=obj.hash)
        pos = Progress.objects.filter(
            user=request.user, **{"movie" if isinstance(obj, Movie) else "episode": obj}
        ).first()
        if not pos:
            return Response({"items": []})
        ceiling = min(pos.time, limited(request.query_params.get("until", int(pos.time)), 0, 500000))
        tracks = tracks.filter(end__lte=ceiling, start__gt=max(0, ceiling - 90)).order_by("-start")
    elif len(text) < 3:
        return Response({"items": []})
    else:
        tracks = tracks.order_by("content_hash", "start")
    if text:
        tracks = tracks.filter(text__icontains=text)
    matches = list(tracks[: 10 if key else 36])
    cards = {t["hash"]: t for t in resolve(request, [row.content_hash for row in matches])}
    return Response(
        {
            "items": [
                dict(**cards[r.content_hash], text=r.text, start=r.start, language=r.language)
                for r in matches
                if r.content_hash in cards
            ]
        }
    )


@api_view(["POST"])
def quality(request):
    payload = request.data
    obj = lookup(request, payload.get("hash"))
    stamp = payload.get("startup_ms")
    PlaybackSample.objects.create(
        hidden=resolve_hidden_mode(request),
        content_hash=obj.hash,
        client=payload["client"] if payload.get("client") in ("tvOS", "Android TV", "Tizen", "webOS") else "web",
        media_format="hls" if str(obj.media).endswith(".m3u8") else "mp4",
        startup_ms=limited(stamp, 0, 3600000) if stamp is not None else None,
        stalled_ms=limited(payload.get("stalled_ms", 0), 0, 86400000),
        played_ms=limited(payload.get("played_ms", 0), 0, 86400000),
        failed=payload.get("failed") is True,
        surface=serializers.ChoiceField(
            choices=["home", "matinee", "search", "explore", "channel", "other"]
        ).run_validation(payload.get("surface", "other")),
    )
    return Response(status=204)


@api_view(["GET"])
def channel(request):
    mood = request.query_params.get("mood", "")
    if mood and mood not in MOODS:
        return Response(status=400)
    qs = candidate_pool(request, dict(minutes=360, unseen=False, exclude=[]))
    pool = list(qs.filter(genre_match(mood)).order_by("hash")[:96])
    if not pool:
        return Response({"items": []})
    # Identical hourly schedule per account, without creating an additional stream.
    import random

    stamp = now()
    random.Random(f"{request.user.pk}/{mood}/{stamp.date()}").shuffle(pool)
    total = sum(int(r.duration) for r in pool)
    if not total:
        return Response({"items": []})
    elapsed = (stamp.hour * 3600 + stamp.minute * 60 + stamp.second) % total
    for i, r in enumerate(pool):
        if elapsed < int(r.duration):
            seq = (pool[i:] + pool[:i])[:5]
            for title in seq:
                title.played = 0
            return Response({"items": [card(o) for o in seq], "position": elapsed})
        elapsed -= int(r.duration)
    return Response({"items": []})


@api_view(["POST"])
@transaction.atomic
def room(request):
    """Short-lived two-person ballot or single-use handoff between one's own devices."""
    if resolve_hidden_mode(request):
        raise Http404
    data = request.data
    user = request.user
    current = now()
    action = data.get("action")
    if action in ("duo", "tv"):
        CinemaRoom.objects.filter(expires__lte=current).delete()
        if CinemaRoom.objects.filter(owner=user).count() >= 12:
            return Response(status=429)
        state = {}
        if action == "duo":
            choices = list(source(request).order_by("-tmdb_votes", "pk").values_list("hash", flat=True)[:120])
            import random

            random.SystemRandom().shuffle(choices)
            state["hashes"] = choices[:9]
        item = CinemaRoom.objects.create(
            code=secrets.token_hex(5).upper(),
            purpose=action,
            owner=user,
            expires=current + timedelta(minutes=10),
            data=state,
        )
    else:
        item = get_object_or_404(
            CinemaRoom.objects.select_for_update(),
            code=str(data.get("code", "")).strip().upper(),
            expires__gt=current,
        )
        state = item.data
        if item.purpose == "tv":
            if item.owner_id != user.pk:
                raise Http404
            if action == "send":
                keys = serializers.ListField(
                    child=serializers.CharField(max_length=36), min_length=1, max_length=2
                ).run_validation(data.get("hashes"))
                if len(resolve(request, keys)) != len(keys) or "hashes" in state:
                    raise Http404
                state["hashes"] = keys
            elif action == "accept" and state.get("hashes"):
                items = resolve(request, state["hashes"])
                item.delete()
                return Response({"items": items})
            elif action != "poll":
                return Response(status=400)
        else:
            if action == "join" and item.guest_id is None and item.owner_id != user.pk:
                item.guest = user
            if user.pk not in (item.owner_id, item.guest_id):
                raise Http404
            if action == "vote":
                chosen = serializers.ListField(
                    child=serializers.CharField(max_length=36), max_length=9
                ).run_validation(data.get("hashes"))
                if set(chosen) - set(state["hashes"]):
                    return Response(status=400)
                slot = "one" if user.pk == item.owner_id else "two"
                if slot in state:
                    return Response(status=409)
                state[slot] = chosen
            elif action not in ("join", "poll", "close"):
                return Response(status=400)
            if action == "close":
                item.delete()
                return Response(status=204)
        if action not in ("poll",):
            item.save()
    matched = "one" in state and "two" in state
    selection = [
        k for k in state.get("hashes", []) if not matched or (k in state["one"] and k in state["two"])
    ]
    return Response(
        dict(
            code=item.code,
            purpose=item.purpose,
            expires=item.expires,
            joined=item.guest_id is not None,
            voted=("one" if user.pk == item.owner_id else "two") in state,
            matched=matched,
            items=resolve(request, selection),
        )
    )
