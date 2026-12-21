"""The web Studio only changes whitelisted catalogue metadata. Storage and user playlists stay separate."""

import os
from pathlib import Path
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.timezone import now
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from agent.budget import status as spending
from shared.cache import redis_cache
from shared.media import media_url
from . import models as m
from .lume import Curator, Metadata, fingerprint
from .visibility import filter_visible, resolve_hidden_mode

# kind -> model, editable columns, relations, parent
SECTIONS = {
    "movie": (m.Movie, Metadata.Meta.fields, {"genre": "genre", "tag": "tag"}, None),
    "library": (m.Content, ("name",), {}, None),
    "series": (
        m.Media,
        (
            "name",
            "date",
            "tagline",
            "description",
            "original_language",
            "tmdb_rating",
            "status",
            "bypass_metadata",
        ),
        {"genre": "genre", "tag": "tag"},
        ("content", "library"),
    ),
    "season": (m.Season, ("title", "number", "date", "description"), {}, ("media", "series")),
    "episode": (m.Episode, ("title", "number", "date", "description"), {"tag": "tag"}, ("season", "season")),
    "genre": (m.Genre, ("name", "description", "featured", "order", "cover_credit"), {}, None),
    "tag": (m.Tag, ("name", "order"), {}, None),
    "gallery": (m.PhotoCollection, ("title", "description"), {"genre": "genre", "tag": "tag"}, None),
    "playlist": (m.Playlist, ("name",), {"movies": "movie", "series": "series"}, None),
}
PLAYABLE = ("movie", "episode")


def scope(request, kind):
    if kind not in SECTIONS:
        raise Http404
    model = SECTIONS[kind][0]
    qs = filter_visible(model.objects.all(), request)
    return qs.filter(user=None) if kind == "playlist" else qs


def form(kind):
    model, fields, _, _ = SECTIONS[kind]
    if kind == "movie":
        return Metadata
    return type(
        "CatalogFields",
        (serializers.ModelSerializer,),
        {
            "Meta": type(
                "Meta",
                (),
                {
                    "model": model,
                    "fields": fields,
                    "extra_kwargs": {
                        "tmdb_rating": {"min_value": 0, "max_value": 10},
                        "number": {"min_value": 0},
                        "order": {"min_value": 0},
                    },
                },
            )
        },
    )


def label(row):
    return (
        getattr(row, "name", None) or getattr(row, "title", None) or ("T" + str(getattr(row, "number", "")))
    )


def summarize(kind, row):
    data = dict(
        hash=row.hash,
        title=label(row),
        cover=media_url(row.cover.url) if row.cover else "",
        date=getattr(row, "date", None),
        modified=row.modified_date,
    )
    if kind in PLAYABLE:
        data.update(
            duration=row.duration,
            width=row.width,
            height=row.height,
            subtitle=bool(row.subtitle_id),
            format=("HLS" if str(row.media).endswith(".m3u8") else "MP4") if row.media else "",
            storyboard=bool(row.storyboard),
        )
    if kind == "season":
        data.update(subtitle_text=row.media.name)
    if kind == "episode":
        data.update(subtitle_text=f"{row.season.media.name} · T{row.season.number} E{row.number}")
    return data


def describe(request, kind, row):
    data = dict(form(kind)(row).data)
    names = {}
    for field, target in SECTIONS[kind][2].items():
        entries = scope(request, target).filter(pk__in=getattr(row, field).values("pk")).order_by("hash")
        names.update({item.hash: label(item) for item in entries})
        data[field] = [item.hash for item in entries]
    return data, names


def record(request, kind, obj, before, after):
    if before == after:
        return
    m.StudioChange.objects.create(editor=request.user, kind=kind, key=obj.hash, before=before, after=after)
    if kind == "movie" and before:
        m.MovieRevision.objects.create(movie=obj, editor=request.user, before=before, after=after)
    transaction.on_commit(lambda: redis_cache.set("catalog:revision", str(now().timestamp())))
    transaction.on_commit(lambda: redis_cache.invalidate_content(obj.hash))


def schema(kind):
    return [
        dict(key=k, type=field.__class__.__name__, required=field.required, nullable=field.allow_null)
        for k, field in form(kind)().fields.items()
    ]


def retrieve(request, kind, row):
    data, names = describe(request, kind, row)
    history = (
        m.StudioChange.objects.filter(kind=kind, key=row.hash).exclude(before={}).order_by("-created")[:12]
    )
    info = dict(
        fields=data,
        names=names,
        version=fingerprint(data),
        schema=schema(kind),
        relations=SECTIONS[kind][2],
        history=list(history.values("id", "created")),
        **summarize(kind, row),
    )
    if kind in PLAYABLE:
        info.update(
            audio=list(row.audio_tracks.values("language", "label")), still=media_url(row.storyboard) or None
        )
    if kind == "gallery":
        info["photos"] = [
            media_url(photo.photo.url)
            for photo in filter_visible(row.photos.all(), request)[:60]
            if photo.photo
        ]
    return info


def validated(request, kind, payload, partial):
    if not isinstance(payload, dict):
        raise serializers.ValidationError("Invalid fields")
    _, columns, relations, _ = SECTIONS[kind]
    if set(payload) - set(columns) - set(relations):
        raise serializers.ValidationError("Protected field")
    data = form(kind)(data=payload, partial=partial)
    data.is_valid(raise_exception=True)
    links = {}
    for name, target in relations.items():
        if name not in payload:
            continue
        keys = serializers.ListField(
            child=serializers.CharField(max_length=36), max_length=500
        ).run_validation(payload[name])
        rows = list(scope(request, target).filter(hash__in=keys))
        if len(rows) != len(set(keys)):
            raise serializers.ValidationError("Unknown entry")
        links[name] = rows
    return data.validated_data, links


def commit_edit(request, kind, row, payload, before):
    changes, links = validated(request, kind, payload, True)
    if "number" in changes:
        parent = SECTIONS[kind][3][0]
        if (
            changes["number"] != row.number
            and type(row)
            .objects.filter(**{parent: getattr(row, parent)}, number=changes["number"])
            .exclude(pk=row.pk)
            .exists()
        ):
            raise serializers.ValidationError("Number in use")
    if changes:
        type(row).objects.filter(pk=row.pk).update(modified_date=now(), **changes)
        row.refresh_from_db()
    for field, items in links.items():
        # Retain associations outside this editor's active scope.
        relation = getattr(row, field)
        visible = set(
            scope(request, SECTIONS[kind][2][field])
            .filter(pk__in=relation.values("pk"))
            .values_list("pk", flat=True)
        )
        keep = {item.pk for item in items}
        relation.remove(*(visible - keep))
        relation.add(*(keep - visible))
    after, _ = describe(request, kind, row)
    record(request, kind, row, before, after)


@api_view(["GET", "POST"])
@permission_classes([Curator])
def inventory(request, kind):
    qs = scope(request, kind)
    model, columns, relations, parent = SECTIONS[kind]
    if request.method == "POST":
        if kind in PLAYABLE:
            return Response(status=405)
        data, links = validated(request, kind, request.data.get("fields", {}), False)
        if parent:
            data[parent[0]] = get_object_or_404(scope(request, parent[1]), hash=request.data.get("parent"))
        with transaction.atomic():
            row = model.objects.create(hidden=resolve_hidden_mode(request), **data)
            for name, items in links.items():
                getattr(row, name).set(items)
            record(request, kind, row, {}, describe(request, kind, row)[0])
        return Response(retrieve(request, kind, row), status=201)
    params = request.query_params
    if parent and params.get("parent"):
        qs = qs.filter(**{parent[0] + "__hash": params["parent"]})
    if kind == "season":
        qs = qs.select_related("media")
    if kind == "episode":
        qs = qs.select_related("season__media")
    term = params.get("q", "").strip()[:130]
    if term:
        match = Q(**{columns[0] + "__icontains": term})
        if kind == "episode":
            match |= Q(season__media__name__icontains=term)
        if kind == "season":
            match |= Q(media__name__icontains=term)
        qs = qs.filter(match)
    checks = {"art": Q(cover="") | Q(cover__isnull=True)}
    if "description" in columns:
        checks["summary"] = Q(description="") | Q(description__isnull=True)
    if "tmdb_rating" in columns:
        checks["rating"] = Q(tmdb_rating__isnull=True)
    if kind in PLAYABLE:
        checks.update(
            media=Q(media="") | Q(media__isnull=True) | Q(duration__lte=0),
            preview=Q(storyboard="") | Q(storyboard__isnull=True),
            subtitles=Q(subtitle__isnull=True),
        )
    counts = qs.aggregate(total=Count("pk"), **{k: Count("pk", filter=q) for k, q in checks.items()})
    qs = qs.filter(checks.get(params.get("issue"), Q()))
    order = {"name": columns[0], "recent": "-created_date", "edited": "-modified_date"}.get(
        params.get("sort"), "-modified_date"
    )
    page = serializers.IntegerField(min_value=0, max_value=100000).run_validation(params.get("page", 0))
    rows = list(qs.order_by(order, "pk")[page * 25 : page * 25 + 26])
    return Response(
        dict(
            counts=counts,
            items=[summarize(kind, obj) for obj in rows[:25]],
            more=len(rows) > 25,
            schema=schema(kind),
            relations=relations,
            parent=parent[1] if parent else None,
        )
    )


@api_view(["GET", "POST"])
@permission_classes([Curator])
def detail(request, kind, key):
    qs = scope(request, kind)
    if request.method == "GET":
        return Response(retrieve(request, kind, get_object_or_404(qs, hash=key)))
    with transaction.atomic():
        row = get_object_or_404(qs.select_for_update(), hash=key)
        before = describe(request, kind, row)[0]
        if fingerprint(before) != request.data.get("version"):
            return Response({"detail": "Outdated version"}, status=409)
        data = request.data.get("fields", {})
        if "restore" in request.data:
            rev = serializers.IntegerField(min_value=1).run_validation(request.data["restore"])
            data = get_object_or_404(m.StudioChange, pk=rev, key=key, kind=kind).before
        commit_edit(request, kind, row, data, before)
        return Response(retrieve(request, kind, row))


@api_view(["POST"])
@permission_classes([Curator])
def batch(request, kind):
    keys = serializers.ListField(
        child=serializers.CharField(max_length=36), min_length=1, max_length=25
    ).run_validation(request.data.get("hashes"))
    action = request.data.get("field")
    if kind not in SECTIONS or action not in SECTIONS[kind][2]:
        return Response(status=400)
    with transaction.atomic():
        items = list(scope(request, kind).filter(hash__in=keys).order_by("pk").select_for_update())
        if len(items) != len(set(keys)):
            raise Http404
        target = get_object_or_404(scope(request, SECTIONS[kind][2][action]), hash=request.data.get("target"))
        for row in items:
            before = describe(request, kind, row)[0]
            commit_edit(request, kind, row, {action: sorted(set(before[action]) | {target.hash})}, before)
    return Response({"updated": len(items)})


def pending(mode):
    if not os.getenv("MEDIA_PIPELINE_SOURCES") and not Path("/app/convert").exists():
        return None
    from .tasks import _resolve_media_pipeline_sources, _iter_candidate_media_files

    paths = []
    for source in _resolve_media_pipeline_sources():
        paths += [
            Path(p)
            for p in _iter_candidate_media_files(source, max_files=5000)
            if ("hidden" in Path(p).parts) == mode
        ]
    return {"count": len(paths), "items": [p.name for p in paths[:18]]}


@api_view(["GET"])
@permission_classes([Curator])
def operations(request):
    mode = resolve_hidden_mode(request)
    stamp = now()
    completed = m.AISubtitleTrack.objects.filter(
        status="completed",
        source_type="ai_generated",
        finished_at__year=stamp.year,
        finished_at__month=stamp.month,
    ).filter(Q(movie__in=scope(request, "movie")) | Q(episode__in=scope(request, "episode")))
    transcription = completed.aggregate(tracks=Count("id"), seconds=Sum("duration"))
    tally = {k: scope(request, k).count() for k in SECTIONS}
    recent = m.Intake.objects.filter(hidden=mode).order_by("-updated")[:45]
    qs = m.PlaybackSample.objects.filter(hidden=mode, created__gte=now() - timedelta(days=7))
    perf = list(
        qs.values("client", "media_format").annotate(
            count=Count("id"),
            errors=Count("id", filter=Q(failed=True)),
            watched=Sum("played_ms"),
            stalled=Sum("stalled_ms"),
        )
    )
    for group in perf:
        starts = qs.filter(
            client=group["client"], media_format=group["media_format"], startup_ms__isnull=False
        ).order_by("startup_ms")
        n = starts.count()
        group["p95"] = starts[(95 * n - 1) // 100].startup_ms if n else None
    summary = list(
        qs.values("surface").annotate(started=Count("id"), kept=Count("id", filter=Q(played_ms__gte=300000)))
    )
    return Response(
        dict(
            counts=tally,
            usage=spending(),
            transcription=transcription,
            imports=list(recent.values()),
            pending=pending(mode),
            auto=os.getenv("MEDIA_PIPELINE_AUTOSCAN_ENABLED", "").lower() in ("1", "true", "yes"),
            consume=settings.MEDIA_CONSUME_INPUTS,
            metrics=perf,
            discovery=summary,
            configured=bool(settings.S3_BUCKET),
            mode="hidden" if mode else "public",
        )
    )


@api_view(["POST"])
@permission_classes([Curator])
def verify(request, kind, key):
    if kind not in PLAYABLE:
        raise Http404
    row = get_object_or_404(scope(request, kind), hash=key)
    if not row.media or not settings.S3_BUCKET:
        return Response({"status": "unconfigured" if row.media else "missing"})
    from shared.helper import Helper
    from .ingest_storage import head, check_existing_video

    try:
        storage = Helper()
        if row.media.name.endswith(".m3u8"):
            # Validate playlists and referenced bytes without requiring a legacy source fingerprint.
            from .ingest_storage import check_hls

            check_hls(storage, row.media.name)
            return Response({"status": "verified_hls"})
        info = head(storage, row.media.name)
        sha = getattr(row, "source_sha256", None)
        if sha and "source-sha256" in info.get("Metadata", {}):
            check_existing_video(storage, row.media.name, sha, sha)
        return Response({"status": "verified", "bytes": info["ContentLength"]})
    except Exception:
        return Response({"status": "unconfirmed"})
