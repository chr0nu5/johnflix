"""
Agent tools: OpenAI function-calling schema, tool implementations and the
search/aliasing/sanitization helpers shared by the chat endpoints.

IMPORTANT — duration convention:
    ``Movie.duration`` and ``Episode.duration`` are stored in SECONDS
    (moviepy extraction and the TMDB enricher both persist seconds).
    Every read in this module treats the field as seconds and converts to
    minutes only for display (``duration // 60``).

Tools that act on behalf of the authenticated user receive the Django
``request`` explicitly via ``execute_tool(..., request=request)`` — there is
no hidden per-function state (the legacy ``._request`` side-channel is gone).
"""

import json
import re
import unicodedata
from difflib import SequenceMatcher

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
from core.recommendation import RecommendationEngine
from django.conf import settings
from django.db.models import Q

GENRE_ALIASES = {
    "acao": "action",
    "action": "action",
    "aventura": "adventure",
    "adventure": "adventure",
    "comedia": "comedy",
    "comedy": "comedy",
    "drama": "drama",
    "terror": "horror",
    "horror": "horror",
    "suspense": "thriller",
    "thriller": "thriller",
    "misterio": "mystery",
    "mystery": "mystery",
    "romance": "romance",
    "ficcao cientifica": "science fiction",
    "science fiction": "science fiction",
    "scifi": "science fiction",
    "sci fi": "science fiction",
    "sci-fi": "science fiction",
    "fantasia": "fantasy",
    "fantasy": "fantasy",
    "animacao": "animation",
    "animation": "animation",
    "crime": "crime",
    "documentario": "documentary",
    "documentary": "documentary",
    "familia": "family",
    "family": "family",
    "historico": "history",
    "history": "history",
    "musica": "music",
    "music": "music",
    "guerra": "war",
    "war": "war",
    "western": "western",
}

GENERIC_SEARCH_STOPWORDS = {
    "a",
    "an",
    "and",
    "ao",
    "aos",
    "as",
    "assistir",
    "com",
    "como",
    "da",
    "das",
    "de",
    "do",
    "dos",
    "e",
    "em",
    "eu",
    "filme",
    "filmes",
    "for",
    "genre",
    "genero",
    "gênero",
    "i",
    "indica",
    "indique",
    "me",
    "movie",
    "movies",
    "no",
    "nos",
    "o",
    "os",
    "para",
    "please",
    "por",
    "pode",
    "poderia",
    "quero",
    "recommend",
    "recomenda",
    "recommended",
    "show",
    "shows",
    "something",
    "sugere",
    "suggest",
    "tag",
    "tags",
    "to",
    "um",
    "uma",
    "watch",
}

CONTENT_TYPE_ALIASES = {
    "movie": "movie",
    "movies": "movie",
    "film": "movie",
    "films": "movie",
    "filme": "movie",
    "filmes": "movie",
    "episode": "episode",
    "episodes": "episode",
    "episodio": "episode",
    "episodios": "episode",
    "tv": "media",
    "show": "media",
    "shows": "media",
    "series": "media",
    "serie": "media",
    "media": "media",
    "content": "content",
    "contents": "content",
    "category": "content",
    "categories": "content",
    "categoria": "content",
    "categorias": "content",
    "all": "all",
}

SEARCH_ORDERING_FIELDS = {
    "relevance",
    "title",
    "-title",
    "date",
    "-date",
    "created_date",
    "-created_date",
    "views",
    "-views",
    "duration",
    "-duration",
}


def _normalize_text(value: str) -> str:
    if not value:
        return ""

    normalized = unicodedata.normalize("NFKD", str(value))
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = normalized.lower()
    normalized = "".join(
        ch if (ch.isalnum() or ch.isspace()) else " " for ch in normalized
    )
    return " ".join(normalized.split())


def _split_csv_values(value: str) -> list:
    if not value:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


def _truncate(text, length: int):
    """Shorten free text for the LLM. Tolerates None (descriptions are nullable)."""
    if not text:
        return None
    if len(text) <= length:
        return text
    return text[:length] + "..."


def _resolve_hidden_mode(user, hidden=False) -> bool:
    if not user:
        return False
    if not user.is_authenticated:
        return False
    if not user.is_superuser:
        return False
    if isinstance(hidden, bool):
        return hidden
    if isinstance(hidden, (int, float)):
        return bool(hidden)
    if isinstance(hidden, str):
        return hidden.strip().lower() in {"1", "true", "yes", "on"}
    return False


def _score_text(value: str, query: str) -> int:
    if not query:
        return 0

    text = _normalize_text(value)
    query_norm = _normalize_text(query)
    if not text or not query_norm:
        return 0
    if text == query_norm:
        return 240
    if text.startswith(query_norm):
        return 170
    if query_norm in text:
        return 110
    compact_text = text.replace(" ", "")
    compact_query = query_norm.replace(" ", "")
    if compact_query and compact_query in compact_text:
        return 105

    ratio = SequenceMatcher(None, compact_query, compact_text).ratio()
    if ratio >= 0.63:
        return int(ratio * 100)
    return 0


def _fuzzy_similarity_score(query: str, candidates: list) -> float:
    query_norm = _normalize_text(query)
    if not query_norm:
        return 0.0

    compact_query = query_norm.replace(" ", "")
    query_tokens = [token for token in query_norm.split() if len(token) >= 3]
    best_score = 0.0

    for candidate in candidates:
        candidate_norm = _normalize_text(candidate)
        if not candidate_norm:
            continue

        score = SequenceMatcher(None, query_norm, candidate_norm).ratio()
        if query_norm in candidate_norm:
            score = max(score, 0.86)

        compact_candidate = candidate_norm.replace(" ", "")
        if compact_query and compact_query in compact_candidate:
            score = max(score, 0.84)
            score = max(
                score, SequenceMatcher(None, compact_query, compact_candidate).ratio()
            )

        # Boost strong token overlap for multi-word typo queries (e.g. "super pig episoed").
        token_matches = sum(
            1 for token in query_tokens if token and token in candidate_norm
        )
        if token_matches >= 2:
            score = max(score, 0.88)
        elif token_matches == 1 and len(query_tokens) == 1:
            score = max(score, 0.84)

        best_score = max(best_score, score)

    return best_score


MARKDOWN_NAV_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]+)\)")
RAW_URL_RE = re.compile(r"(?<!\()https?://[^\s)]+")


def _sanitize_agent_response_text(text: str, navigate_to: str = None) -> str:
    """
    Remove markdown/raw links from assistant text.
    Navigation is handled by `navigate_to` in response payload, not by inline links.
    """
    if not text:
        return text

    sanitized = MARKDOWN_NAV_LINK_RE.sub(r"\1", text)
    sanitized = RAW_URL_RE.sub("", sanitized)

    if navigate_to:
        sanitized = sanitized.replace(navigate_to, "")
        full_frontend_path = f"{settings.FRONTEND_URL}{navigate_to}"
        sanitized = sanitized.replace(full_frontend_path, "")

    sanitized = re.sub(r"[ \t]{2,}", " ", sanitized)
    sanitized = re.sub(r"\n{3,}", "\n\n", sanitized)
    return sanitized.strip()


def _expand_genre_terms(genres: str = "", query: str = "") -> list:
    terms = _split_csv_values(genres)
    normalized_query = _normalize_text(query)

    if normalized_query:
        padded_query = f" {normalized_query} "
        for alias, canonical in GENRE_ALIASES.items():
            if f" {alias} " in padded_query:
                terms.append(canonical)

    deduped = []
    seen = set()
    for term in terms:
        norm_term = _normalize_text(term)
        mapped = GENRE_ALIASES.get(norm_term, norm_term)
        if mapped and mapped not in seen:
            seen.add(mapped)
            deduped.append(mapped)
    return deduped


def _resolve_genre_filter_groups(genre_terms: list, hidden_mode: bool = False):
    if not genre_terms:
        return [], []

    genre_qs = Genre.objects.filter(hidden=hidden_mode)
    catalog = [
        {"hash": genre.hash, "name": _normalize_text(genre.name)} for genre in genre_qs
    ]

    groups = []
    unmatched = []
    for raw_term in genre_terms:
        norm_term = _normalize_text(raw_term)
        mapped_term = GENRE_ALIASES.get(norm_term, norm_term)
        tokens = mapped_term.split()
        matched_hashes = set()

        for entry in catalog:
            name = entry["name"]
            if (
                mapped_term == name
                or mapped_term in name
                or name in mapped_term
                or (tokens and all(token in name for token in tokens))
            ):
                matched_hashes.add(entry["hash"])

        if matched_hashes:
            groups.append(matched_hashes)
        else:
            unmatched.append(raw_term)

    return groups, unmatched


def _resolve_tag_filter_groups(tag_terms: list, hidden_mode: bool = False):
    if not tag_terms:
        return [], []

    tag_qs = Tag.objects.filter(hidden=hidden_mode)
    catalog = [{"hash": tag.hash, "name": _normalize_text(tag.name)} for tag in tag_qs]

    groups = []
    unmatched = []
    for raw_term in tag_terms:
        norm_term = _normalize_text(raw_term)
        tokens = norm_term.split()
        matched_hashes = set()

        for entry in catalog:
            name = entry["name"]
            if (
                norm_term == name
                or norm_term in name
                or name in norm_term
                or (tokens and all(token in name for token in tokens))
            ):
                matched_hashes.add(entry["hash"])

        if matched_hashes:
            groups.append(matched_hashes)
        else:
            unmatched.append(raw_term)

    return groups, unmatched


def _infer_content_types(content_types: str = "") -> set:
    if not content_types:
        return {"movie", "episode", "media", "content"}

    requested = set()
    for raw_item in _split_csv_values(content_types):
        normalized = _normalize_text(raw_item)
        mapped = CONTENT_TYPE_ALIASES.get(normalized)
        if mapped == "all":
            return {"movie", "episode", "media", "content"}
        if mapped:
            requested.add(mapped)

    if not requested:
        return {"movie", "episode", "media", "content"}
    return requested


def _extract_effective_text_query(query: str, has_genre_filters: bool = False) -> str:
    base_query = (query or "").strip()
    if not base_query:
        return ""

    if not has_genre_filters:
        return base_query

    normalized = _normalize_text(base_query)
    terms_to_strip = set(GENERIC_SEARCH_STOPWORDS) | set(GENRE_ALIASES.keys())
    cleaned_tokens = [
        token for token in normalized.split() if token not in terms_to_strip
    ]
    return " ".join(cleaned_tokens)


def recommend_movies_tool(query: str, user):
    """Tool to search and recommend movies from the library."""
    search_results = advanced_search_tool(
        query=query,
        content_types="movie",
        ordering="-views",
        user=user,
    )[:5]

    if not search_results:
        recommendation = RecommendationEngine(user=user, limit=5)
        movies = recommendation.get_collaborative_recommendations()[:5]
        search_results = []
        for movie in movies:
            search_results.append(
                {
                    "title": movie.title,
                    "hash": movie.hash,
                    "description": movie.description[:200]
                    if movie.description
                    else "No description available",
                    "url": f"/player/{movie.hash}",
                    "duration": f"{movie.duration // 60} min"
                    if movie.duration
                    else "Unknown",
                    "date": str(movie.date) if movie.date else "Unknown",
                    "type": "movie",
                }
            )

    return search_results


def search_genres_tool(query: str = ""):
    """Tool to search for available genres in the library"""
    if query:
        genres = Genre.objects.filter(hidden=False, name__icontains=query)[:10]
    else:
        genres = Genre.objects.filter(hidden=False)[:20]

    results = []
    for genre in genres:
        results.append(
            {
                "name": genre.name,
                "hash": genre.hash,
                "url": f"/genre/{genre.hash}",
                "description": genre.description[:150] if genre.description else None,
            }
        )

    return results


def search_movies_tool(query: str, user):
    """Tool to search for movies in the library with detailed information."""
    results = advanced_search_tool(
        query=query,
        content_types="movie",
        ordering="-views",
        user=user,
    )[:10]

    if results:
        return results

    recommendation = RecommendationEngine(user=user, limit=10)
    movies = recommendation.get_collaborative_recommendations()[:10]

    fallback = []
    for movie in movies:
        fallback.append(
            {
                "title": movie.title,
                "hash": movie.hash,
                "url": f"/player/{movie.hash}",
                "description": movie.description[:200] if movie.description else None,
                "duration": f"{movie.duration // 60} min" if movie.duration else None,
                "year": movie.date.year if movie.date else None,
                "genres": [g.name for g in movie.genre.all()[:3]],
                "type": "movie",
            }
        )

    return fallback


def search_tags_tool(query: str = ""):
    """Tool to search for available tags in the library"""
    # Note: We don't filter by hidden for tags since they are metadata
    if query:
        tags = Tag.objects.filter(name__icontains=query)[:10]
    else:
        tags = Tag.objects.all()[:20]

    results = []
    for tag in tags:
        results.append(
            {
                "name": tag.name,
                "hash": tag.hash,
                "url": f"/tag/{tag.hash}",
            }
        )

    return results


def search_shows_tool(query: str, user=None):
    """Tool to search for TV shows/series in the library."""
    return advanced_search_tool(
        query=query,
        content_types="media",
        ordering="relevance",
        user=user,
    )[:10]


def advanced_search_tool(
    query: str = "",
    genres: str = "",
    tags: str = "",
    ordering: str = "relevance",
    content_types: str = "",
    hidden: bool = False,
    user=None,
):
    """
    Advanced search tool across movies, episodes, shows (media), and content categories.

    Parameters:
    - query: Free text search
    - genres: Comma-separated genre names (e.g., "Action,Drama")
    - tags: Comma-separated actor/director names (e.g., "Brad Pitt,Morgan Freeman")
    - content_types: Comma-separated content types (movie,episode,media,content). Empty = all.
    - hidden: Superusers only. true => search hidden=True catalog, false => hidden=False.
    - ordering: Sort results by field. Options:
        - "relevance" (best text/category match)
        - "title" or "-title" (A-Z or Z-A)
        - "date" or "-date" (oldest/newest release year)
        - "created_date" or "-created_date" (oldest/newest added)
        - "views" or "-views" (least/most viewed)
        - "duration" or "-duration" (shortest/longest)

    Returns mixed content results matching ALL criteria (AND logic).
    """
    hidden_mode = _resolve_hidden_mode(user, hidden)
    requested_types = _infer_content_types(content_types)

    genre_terms = _expand_genre_terms(genres=genres, query=query)
    genre_groups, unmatched_genres = _resolve_genre_filter_groups(
        genre_terms, hidden_mode=hidden_mode
    )
    if unmatched_genres:
        return []

    tag_terms = _split_csv_values(tags)
    tag_groups, unmatched_tags = _resolve_tag_filter_groups(
        tag_terms, hidden_mode=hidden_mode
    )
    if unmatched_tags:
        return []

    effective_query = _extract_effective_text_query(
        query=query, has_genre_filters=bool(genre_terms)
    )
    if effective_query and len(effective_query) < 2:
        effective_query = ""

    normalized_query_tokens = _normalize_text(effective_query).split()
    compact_query = "".join(normalized_query_tokens)
    use_strict_text_filter = bool(
        effective_query and len(normalized_query_tokens) == 1 and len(compact_query) >= 5
    )

    ordering = ordering if ordering in SEARCH_ORDERING_FIELDS else "-created_date"
    if not effective_query and ordering == "relevance":
        ordering = "-created_date"

    max_per_bucket = 250
    results = []

    # Movies
    if "movie" in requested_types:
        movie_queryset = Movie.objects.filter(hidden=hidden_mode).prefetch_related(
            "genre", "tag"
        )
        if use_strict_text_filter:
            movie_queryset = movie_queryset.filter(
                Q(title__icontains=effective_query)
                | Q(description__icontains=effective_query)
            )
        for group in genre_groups:
            movie_queryset = movie_queryset.filter(genre__hash__in=group)
        for group in tag_groups:
            movie_queryset = movie_queryset.filter(tag__hash__in=group)

        for movie in movie_queryset.distinct()[:max_per_bucket]:
            movie_genres = [genre.name for genre in movie.genre.all()[:4]]
            movie_tags = [tag.name for tag in movie.tag.all()[:6]]
            text_relevance = _score_text(movie.title, effective_query)
            text_relevance += _score_text(movie.description, effective_query) // 2

            results.append(
                {
                    "title": movie.title,
                    "hash": movie.hash,
                    "url": f"/player/{movie.hash}",
                    "description": movie.description[:240] if movie.description else None,
                    "duration": f"{movie.duration // 60} min"
                    if movie.duration
                    else None,
                    "year": movie.date.year if movie.date else None,
                    "date": movie.date.isoformat() if movie.date else None,
                    "created_date": (
                        movie.created_date.isoformat() if movie.created_date else ""
                    ),
                    "genres": movie_genres,
                    "cast": movie_tags,
                    "views": movie.views or 0,
                    "type": "movie",
                    "_text_relevance": text_relevance,
                    "_relevance": text_relevance + 16,
                }
            )

    # Episodes
    if "episode" in requested_types:
        episode_queryset = Episode.objects.select_related("season__media__content").filter(
            hidden=hidden_mode
        )
        if not hidden_mode:
            episode_queryset = episode_queryset.filter(
                season__hidden=False,
                season__media__hidden=False,
                season__media__content__hidden=False,
            )
        if use_strict_text_filter:
            episode_queryset = episode_queryset.filter(
                Q(title__icontains=effective_query)
                | Q(description__icontains=effective_query)
                | Q(season__media__name__icontains=effective_query)
                | Q(season__media__content__name__icontains=effective_query)
            )
        for group in genre_groups:
            episode_queryset = episode_queryset.filter(
                season__media__genre__hash__in=group
            )
        for group in tag_groups:
            episode_queryset = episode_queryset.filter(
                Q(tag__hash__in=group) | Q(season__media__tag__hash__in=group)
            )

        for episode in episode_queryset.distinct()[:max_per_bucket]:
            media = episode.season.media if episode.season else None
            content = media.content if media else None
            episode_genres = [genre.name for genre in media.genre.all()[:4]] if media else []
            episode_tags = [tag.name for tag in episode.tag.all()[:6]]

            text_relevance = _score_text(episode.title, effective_query)
            text_relevance += _score_text(episode.description, effective_query) // 2
            if media:
                text_relevance += _score_text(media.name, effective_query) // 2
            if content:
                text_relevance += _score_text(content.name, effective_query) // 3

            results.append(
                {
                    "title": episode.title,
                    "hash": episode.hash,
                    "url": f"/player/{episode.hash}",
                    "description": episode.description[:240]
                    if episode.description
                    else None,
                    "duration": f"{episode.duration // 60} min"
                    if episode.duration
                    else None,
                    "year": episode.date.year if episode.date else None,
                    "date": episode.date.isoformat() if episode.date else None,
                    "created_date": (
                        episode.created_date.isoformat()
                        if episode.created_date
                        else ""
                    ),
                    "genres": episode_genres,
                    "cast": episode_tags,
                    "views": episode.views or 0,
                    "season": episode.season.number if episode.season else None,
                    "episode": episode.number,
                    "media_hash": media.hash if media else None,
                    "media_name": media.name if media else None,
                    "content_hash": content.hash if content else None,
                    "content_name": content.name if content else None,
                    "type": "episode",
                    "_text_relevance": text_relevance,
                    "_relevance": text_relevance + 12,
                }
            )

    # Media (TV shows)
    if "media" in requested_types:
        media_queryset = Media.objects.select_related("content").prefetch_related(
            "genre", "tag"
        ).filter(hidden=hidden_mode)
        if not hidden_mode:
            media_queryset = media_queryset.filter(content__hidden=False)
        if use_strict_text_filter:
            media_queryset = media_queryset.filter(
                Q(name__icontains=effective_query)
                | Q(description__icontains=effective_query)
                | Q(content__name__icontains=effective_query)
            )
        for group in genre_groups:
            media_queryset = media_queryset.filter(genre__hash__in=group)
        for group in tag_groups:
            media_queryset = media_queryset.filter(tag__hash__in=group)

        for media in media_queryset.distinct()[:max_per_bucket]:
            media_genres = [genre.name for genre in media.genre.all()[:4]]
            media_tags = [tag.name for tag in media.tag.all()[:6]]
            seasons_count = media.season_set.filter(hidden=hidden_mode).count()
            text_relevance = _score_text(media.name, effective_query)
            text_relevance += _score_text(media.description, effective_query) // 2
            text_relevance += _score_text(
                media.content.name if media.content else "", effective_query
            ) // 3

            results.append(
                {
                    "title": media.name,
                    "hash": media.hash,
                    "url": f"/media/{media.hash}",
                    "description": media.description[:240] if media.description else None,
                    "duration": None,
                    "year": media.date.year if media.date else None,
                    "date": media.date.isoformat() if media.date else None,
                    "created_date": (
                        media.created_date.isoformat() if media.created_date else ""
                    ),
                    "genres": media_genres,
                    "cast": media_tags,
                    "views": media.views if hasattr(media, "views") else 0,
                    "seasons": seasons_count,
                    "content_hash": media.content.hash if media.content else None,
                    "content_name": media.content.name if media.content else None,
                    "type": "media",
                    "_text_relevance": text_relevance,
                    "_relevance": text_relevance + 10,
                }
            )

    # Content categories
    if "content" in requested_types:
        content_queryset = Content.objects.filter(hidden=hidden_mode)
        if use_strict_text_filter:
            content_queryset = content_queryset.filter(name__icontains=effective_query)
        if not hidden_mode:
            content_queryset = content_queryset.filter(media__hidden=False)
        for group in genre_groups:
            content_queryset = content_queryset.filter(media__genre__hash__in=group)
        for group in tag_groups:
            content_queryset = content_queryset.filter(media__tag__hash__in=group)

        for content in content_queryset.distinct()[:max_per_bucket]:
            text_relevance = _score_text(content.name, effective_query)
            results.append(
                {
                    "title": content.name,
                    "hash": content.hash,
                    "url": f"/content/{content.hash}",
                    "description": None,
                    "duration": None,
                    "year": None,
                    "date": None,
                    "created_date": (
                        content.created_date.isoformat() if content.created_date else ""
                    ),
                    "genres": [],
                    "cast": [],
                    "views": 0,
                    "type": "content",
                    "_text_relevance": text_relevance,
                    "_relevance": text_relevance + 8,
                }
            )

    if not results:
        return []

    if effective_query:
        results = [
            item for item in results if int(item.get("_text_relevance", 0) or 0) > 0
        ]
        if not results:
            return []

    if ordering == "relevance":
        results.sort(
            key=lambda item: (item.get("_relevance", 0), item.get("created_date", "")),
            reverse=True,
        )
    else:
        reverse = ordering.startswith("-")
        field = ordering[1:] if reverse else ordering
        if field == "title":
            results.sort(key=lambda item: (item.get("title") or "").lower(), reverse=reverse)
        elif field == "date":
            results.sort(key=lambda item: item.get("date") or "", reverse=reverse)
        elif field == "views":
            results.sort(key=lambda item: item.get("views") or 0, reverse=reverse)
        elif field == "duration":
            results.sort(
                key=lambda item: int((item.get("duration") or "0").split(" ")[0])
                if isinstance(item.get("duration"), str)
                else 0,
                reverse=reverse,
            )
        else:
            results.sort(
                key=lambda item: item.get("created_date") or "",
                reverse=reverse,
            )

    final_results = []
    for item in results[:20]:
        clean_item = dict(item)
        clean_item.pop("_relevance", None)
        clean_item.pop("_text_relevance", None)
        final_results.append(clean_item)

    return final_results


def navigate_to_tool(destination: str):
    """Tool to navigate user to a specific page in the app"""
    # Validate destination paths
    valid_paths = [
        "home",
        "movies",
        "genres",
        "tags",
        "watchlist",
        "search",
        "galleries",
        "photos",
    ]

    # Check if it's a valid path or a specific content URL
    if (
        destination.startswith("/player/")
        or destination.startswith("/genre/")
        or destination.startswith("/tag/")
        or destination.startswith("/seasons/")
        or destination.startswith("/media/")
        or destination.startswith("/content/")
    ):
        return {"path": destination}
    elif destination in valid_paths:
        return {"path": f"/{destination}"}
    else:
        return {"path": "/home"}


def get_active_media_context(current_media_hash: str = None):
    """Resolve current hash to movie or episode context payload."""
    if not current_media_hash:
        return None

    try:
        movie = Movie.objects.get(hash=current_media_hash, hidden=False)
        return {
            "type": "movie",
            "hash": movie.hash,
            "title": movie.title,
            "description": movie.description,
            "duration": movie.duration,
            "year": movie.date.year if movie.date else None,
            "release_date": movie.date.strftime("%Y-%m-%d") if movie.date else None,
            "genres": [g.name for g in movie.genre.all()],
            "cast_and_crew": [t.name for t in movie.tag.all()],
            "views": movie.views,
            "url": f"/player/{movie.hash}",
        }
    except Movie.DoesNotExist:
        pass

    try:
        episode = Episode.objects.select_related("season__media").get(
            hash=current_media_hash, hidden=False, season__hidden=False,
            season__media__hidden=False, season__media__content__hidden=False,
        )
        media = episode.season.media if episode.season else None
        return {
            "type": "episode",
            "hash": episode.hash,
            "title": episode.title,
            "description": episode.description,
            "duration": episode.duration,
            "season": episode.season.number if episode.season else None,
            "episode": episode.number,
            "series_title": media.name if media else None,
            "genres": [g.name for g in media.genre.all()] if media else [],
            "url": f"/player/{episode.hash}",
        }
    except Episode.DoesNotExist:
        return None


def get_current_movie_info_tool(current_movie_hash: str = None):
    """
    Get detailed information about the movie or episode currently being watched.
    Use this when the user asks about 'this movie', 'this film', 'what I'm watching',
    'the current movie', etc.

    Parameters:
    - current_movie_hash: Hash of the currently playing movie (provided in context)

    Returns detailed information about the active movie/episode.
    """
    if not current_movie_hash:
        return {"error": "No movie is currently being watched"}

    context = get_active_media_context(current_movie_hash)
    if not context:
        return {"error": "Movie or episode not found"}
    return context


def fuzzy_search_catalog_tool(
    query: str,
    threshold: float = 0.56,
    content_types: str = "",
    user=None,
    hidden: bool = False,
):
    """
    Fuzzy search across the full catalog (movies, episodes, media, and content).

    This handles misspellings and approximate titles better than strict search.
    """
    if not query or len(query.strip()) < 2:
        return {"error": "Query too short"}

    hidden_mode = _resolve_hidden_mode(user, hidden)
    requested_types = _infer_content_types(content_types)
    results = []

    if "movie" in requested_types:
        movie_queryset = Movie.objects.filter(hidden=hidden_mode).prefetch_related(
            "genre", "tag"
        )
        for movie in movie_queryset:
            genre_names = [genre.name for genre in movie.genre.all()[:4]]
            tag_names = [tag.name for tag in movie.tag.all()[:6]]
            score = _fuzzy_similarity_score(
                query, [movie.title, movie.description, *genre_names, *tag_names]
            )
            if score >= threshold:
                results.append(
                    {
                        "title": movie.title,
                        "hash": movie.hash,
                        "url": f"/player/{movie.hash}",
                        "description": movie.description[:240]
                        if movie.description
                        else None,
                        "duration": f"{movie.duration // 60} min"
                        if movie.duration
                        else None,
                        "year": movie.date.year if movie.date else None,
                        "genres": genre_names,
                        "cast": tag_names,
                        "views": movie.views,
                        "type": "movie",
                        "similarity_score": round(score, 2),
                    }
                )

    if "episode" in requested_types:
        episode_queryset = Episode.objects.select_related("season__media__content").filter(
            hidden=hidden_mode
        )
        if not hidden_mode:
            episode_queryset = episode_queryset.filter(
                season__hidden=False,
                season__media__hidden=False,
                season__media__content__hidden=False,
            )
        for episode in episode_queryset:
            media = episode.season.media if episode.season else None
            content = media.content if media else None
            score = _fuzzy_similarity_score(
                query,
                [
                    episode.title,
                    episode.description,
                    media.name if media else "",
                    content.name if content else "",
                ],
            )
            if score >= threshold:
                results.append(
                    {
                        "title": episode.title,
                        "hash": episode.hash,
                        "url": f"/player/{episode.hash}",
                        "description": episode.description[:240]
                        if episode.description
                        else None,
                        "duration": f"{episode.duration // 60} min"
                        if episode.duration
                        else None,
                        "year": episode.date.year if episode.date else None,
                        "media_hash": media.hash if media else None,
                        "media_name": media.name if media else None,
                        "content_hash": content.hash if content else None,
                        "content_name": content.name if content else None,
                        "views": episode.views,
                        "type": "episode",
                        "similarity_score": round(score, 2),
                    }
                )

    if "media" in requested_types:
        media_queryset = Media.objects.select_related("content").prefetch_related(
            "genre", "tag"
        ).filter(hidden=hidden_mode)
        if not hidden_mode:
            media_queryset = media_queryset.filter(content__hidden=False)
        for media in media_queryset:
            genre_names = [genre.name for genre in media.genre.all()[:4]]
            tag_names = [tag.name for tag in media.tag.all()[:6]]
            score = _fuzzy_similarity_score(
                query,
                [
                    media.name,
                    media.description,
                    media.content.name if media.content else "",
                    *genre_names,
                    *tag_names,
                ],
            )
            if score >= threshold:
                results.append(
                    {
                        "title": media.name,
                        "hash": media.hash,
                        "url": f"/media/{media.hash}",
                        "description": media.description[:240]
                        if media.description
                        else None,
                        "year": media.date.year if media.date else None,
                        "genres": genre_names,
                        "cast": tag_names,
                        "content_hash": media.content.hash if media.content else None,
                        "content_name": media.content.name if media.content else None,
                        "type": "media",
                        "similarity_score": round(score, 2),
                    }
                )

    if "content" in requested_types:
        content_queryset = Content.objects.filter(hidden=hidden_mode)
        if not hidden_mode:
            content_queryset = content_queryset.filter(media__hidden=False).distinct()
        for content in content_queryset:
            score = _fuzzy_similarity_score(query, [content.name])
            if score >= threshold:
                results.append(
                    {
                        "title": content.name,
                        "hash": content.hash,
                        "url": f"/content/{content.hash}",
                        "description": f"Content category: {content.name}",
                        "type": "content",
                        "similarity_score": round(score, 2),
                    }
                )

    results.sort(
        key=lambda item: (
            item.get("similarity_score", 0),
            item.get("views", 0),
            item.get("year") or 0,
        ),
        reverse=True,
    )
    return results[:20]


def fuzzy_search_movies_tool(
    query: str, threshold: float = 0.6, user=None, hidden: bool = False
):
    """Backward-compatible movie-only fuzzy search wrapper."""
    return fuzzy_search_catalog_tool(
        query=query,
        threshold=threshold,
        content_types="movie",
        user=user,
        hidden=hidden,
    )


def search_series_tool(
    query: str = "", threshold: float = 0.5, user=None, hidden: bool = False
):
    """
    Search for TV series, shows, and content using fuzzy matching.
    Searches in Content names and Media names (e.g., "Super Pig").

    Parameters:
    - query: The search term (series/show name)
    - threshold: Similarity threshold (0.0 to 1.0, default 0.5)

    Returns series/shows sorted by similarity score.
    """
    if not query or len(query) < 2:
        return {"error": "Query too short"}

    results = []
    query_lower = query.lower()

    # Search in Media (individual series within a Content)
    hidden_mode = _resolve_hidden_mode(user, hidden)

    all_media = Media.objects.filter(hidden=hidden_mode).prefetch_related("genre", "content")
    if not hidden_mode:
        all_media = all_media.filter(content__hidden=False)

    for media in all_media:
        name_lower = media.name.lower()

        # Calculate similarity ratio
        ratio = SequenceMatcher(None, query_lower, name_lower).ratio()

        # Boost if query is contained in name
        if query_lower in name_lower:
            ratio = max(ratio, 0.8)

        if ratio >= threshold:
            # Get first episode for preview
            first_season = media.season_set.filter(hidden=hidden_mode).order_by("number").first()
            first_episode_hash = None
            if first_season:
                first_episode = (
                    first_season.episode_set.filter(hidden=hidden_mode)
                    .order_by("number")
                    .first()
                )
                if first_episode:
                    first_episode_hash = first_episode.hash

            genre_names = [g.name for g in media.genre.all()[:3]]

            results.append(
                {
                    "title": media.name,
                    "hash": media.hash,
                    "url": f"/media/{media.hash}",
                    "first_episode_url": f"/player/{first_episode_hash}"
                    if first_episode_hash
                    else None,
                    "description": media.description[:200]
                    if media.description
                    else None,
                    "year": media.date.year if media.date else None,
                    "genres": genre_names,
                    "content_type": "series",
                    "similarity_score": round(ratio, 2),
                }
            )

    # Also search in Content names
    all_contents = Content.objects.filter(hidden=hidden_mode)

    for content in all_contents:
        name_lower = content.name.lower()

        ratio = SequenceMatcher(None, query_lower, name_lower).ratio()

        if query_lower in name_lower:
            ratio = max(ratio, 0.8)

        if ratio >= threshold:
            results.append(
                {
                    "title": content.name,
                    "hash": content.hash,
                    "url": f"/content/{content.hash}",
                    "description": f"Content category: {content.name}",
                    "content_type": "content",
                    "similarity_score": round(ratio, 2),
                }
            )

    # Sort by similarity score (highest first)
    results.sort(key=lambda x: x["similarity_score"], reverse=True)

    return results[:20]


def create_playlist_tool(
    name: str,
    movie_hashes: list = None,
    genres: str = "",
    count: int = 5,
    request=None,
):
    """
    Create a new private playlist for the user.

    Args:
        name: Name of the playlist
        movie_hashes: Optional list of movie hashes to add to the playlist
        genres: Optional genre filter to auto-populate playlist (e.g., "Action", "Romance")
        count: Number of movies to add when using genre filter (default 5)
        request: Authenticated Django request (passed by execute_tool)

    Returns:
        Dictionary with playlist details and success message
    """
    try:
        if not request or not request.user.is_authenticated:
            return {
                "success": False,
                "error": "User must be authenticated to create playlists",
            }

        # Check if playlist with same name already exists for this user (prevent duplicates)
        existing = Playlist.objects.filter(name=name, user=request.user).first()
        if existing:
            return {
                "success": False,
                "error": f"You already have a playlist named '{name}'",
                "playlist_hash": existing.hash,
                "url": "/my-playlists",
            }

        # Create the playlist
        playlist = Playlist.objects.create(name=name, user=request.user)

        # Add movies if provided
        added_count = 0

        # Option 1: Add movies by hashes
        if movie_hashes:
            # Ensure movie_hashes is a list
            if isinstance(movie_hashes, str):
                try:
                    movie_hashes = json.loads(movie_hashes)
                except Exception:
                    movie_hashes = [movie_hashes]

            if movie_hashes and len(movie_hashes) > 0:
                movies = Movie.objects.filter(hash__in=movie_hashes, hidden=False)
                playlist.movies.set(movies)
                added_count = movies.count()

        # Option 2: Auto-populate by genre
        elif genres:
            # Use advanced_search_tool to find movies
            search_results = advanced_search_tool(
                query="",
                genres=genres,
                tags="",
                ordering="-views",
                content_types="movie",
                user=request.user,
            )

            if search_results and len(search_results) > 0:
                # Get hashes from search results
                movie_hashes = [m["hash"] for m in search_results[:count]]
                movies = Movie.objects.filter(hash__in=movie_hashes, hidden=False)
                playlist.movies.set(movies)
                added_count = movies.count()

        # Return with URL for auto-navigation
        return {
            "success": True,
            "playlist_name": playlist.name,
            "playlist_hash": playlist.hash,
            "movies_added": added_count,
            "url": "/my-playlists",
            "message": f"✅ Playlist '{name}' created successfully!"
            + (f" Added {added_count} movies." if added_count > 0 else ""),
        }
    except Exception as e:
        return {"success": False, "error": f"Failed to create playlist: {str(e)}"}


def mood_recommendation_tool(mood: str, duration: str = "any", context: str = ""):
    """
    Recommend movies based on mood, occasion, and context.

    Args:
        mood: User's mood (relaxing, funny, tense, romantic, exciting, sad, inspirational)
        duration: Preferred duration (short: <90min, medium: 90-120min, long: >120min, any)
        context: Additional context (after_work, family, date_night, alone, friends)

    Returns:
        List of movie recommendations matching the mood
    """

    # Map moods to genres
    mood_map = {
        "relaxing": ["Drama", "Romance"],
        "funny": ["Comedy"],
        "tense": ["Thriller", "Horror", "Mystery"],
        "romantic": ["Romance"],
        "exciting": ["Action", "Adventure"],
        "sad": ["Drama"],
        "inspirational": ["Drama", "History"],
    }

    # Get genres for mood
    genres = mood_map.get(mood.lower(), [])
    if not genres:
        genres = []

    # Build query
    queryset = Movie.objects.filter(hidden=False)

    # Filter by genre if available
    if genres:
        queryset = queryset.filter(genre__name__in=genres).distinct()

    # Filter by duration (Movie.duration is stored in SECONDS)
    if duration == "short":
        queryset = queryset.filter(duration__lt=90 * 60)
    elif duration == "medium":
        queryset = queryset.filter(duration__gte=90 * 60, duration__lte=120 * 60)
    elif duration == "long":
        queryset = queryset.filter(duration__gt=120 * 60)

    # Order by views
    queryset = queryset.order_by("-views")[:10]

    results = []
    for movie in queryset:
        results.append(
            {
                "title": movie.title,
                "hash": movie.hash,
                "url": f"/player/{movie.hash}",
                "description": _truncate(movie.description, 150),
                "duration": f"{int(movie.duration // 60)} min"
                if movie.duration
                else "N/A",
                "year": movie.date.year if movie.date else None,
                "genres": [g.name for g in movie.genre.all()[:3]],
            }
        )

    return results


def compare_movies_tool(movie_hashes: list):
    """
    Compare movies and help user decide which one to watch.

    Args:
        movie_hashes: List of 2-3 movie hashes to compare

    Returns:
        Comparison data with recommendation
    """

    if not movie_hashes or len(movie_hashes) < 2:
        return {"error": "Need at least 2 movies to compare"}

    movies = Movie.objects.filter(hash__in=movie_hashes[:3], hidden=False)

    comparisons = []
    for movie in movies:
        comparisons.append(
            {
                "title": movie.title,
                "hash": movie.hash,
                "year": movie.date.year if movie.date else None,
                # Movie.duration is seconds; expose a human-readable value.
                "duration": f"{int(movie.duration // 60)} min"
                if movie.duration
                else None,
                "rating": movie.tmdb_rating,
                "votes": movie.tmdb_votes,
                "views": movie.views,
                "genres": [g.name for g in movie.genre.all()],
                "description": _truncate(movie.description, 200),
            }
        )

    # Simple recommendation: highest rating with most votes
    if comparisons:
        best = max(comparisons, key=lambda x: (x["rating"] or 0, x["votes"] or 0))
        return {
            "comparisons": comparisons,
            "recommendation": best["title"],
            "reason": f"Highest rating ({best['rating']}) with {best['votes']} votes",
        }

    return {"comparisons": comparisons}


def find_by_person_tool(person_name: str, role: str = "any"):
    """
    Find movies by actor, director, or crew member.

    Args:
        person_name: Name of the person to search for
        role: Type of role (actor, director, any)

    Returns:
        List of movies featuring this person
    """

    # Search in tags (which include cast and crew)
    tags = Tag.objects.filter(name__icontains=person_name, hidden=False)

    if not tags.exists():
        return []

    # Get movies with these tags
    movies = Movie.objects.filter(tag__in=tags, hidden=False).distinct()[:20]

    results = []
    for movie in movies:
        results.append(
            {
                "title": movie.title,
                "hash": movie.hash,
                "url": f"/player/{movie.hash}",
                "year": movie.date.year if movie.date else None,
                "description": _truncate(movie.description, 150),
                "genres": [g.name for g in movie.genre.all()[:3]],
            }
        )

    return results


def get_watch_stats_tool(request=None):
    """
    Get user's watch statistics and patterns.

    Args:
        request: Authenticated Django request (passed by execute_tool)

    Returns:
        Statistics about viewing habits
    """

    if not request or not request.user.is_authenticated:
        return {"error": "User must be authenticated"}

    user = request.user

    # Get all progress for user (only movies, not episodes)
    progress = Progress.objects.filter(user=user, movie__isnull=False).select_related(
        "movie"
    )

    # Calculate completed movies (watched >90% of duration)
    completed = []
    in_progress = []
    total_minutes = 0

    for p in progress:
        if p.movie and p.movie.duration:
            # Movie.duration is already stored in seconds.
            duration_seconds = p.movie.duration
            completion_percentage = (
                (p.time / duration_seconds) * 100 if duration_seconds > 0 else 0
            )

            if completion_percentage >= 90:
                completed.append(p)
                total_minutes += p.movie.duration // 60
            elif completion_percentage > 5:  # At least 5% watched
                in_progress.append(p)

    # Get favorite genres
    genre_counts = {}
    for p in completed:
        if p.movie:
            for genre in p.movie.genre.all():
                genre_counts[genre.name] = genre_counts.get(genre.name, 0) + 1

    favorite_genres = sorted(genre_counts.items(), key=lambda x: x[1], reverse=True)[:5]

    return {
        "total_movies_watched": len(completed),
        "total_watch_time_minutes": int(total_minutes),
        "total_watch_time_hours": round(total_minutes / 60, 1),
        "movies_in_progress": len(in_progress),
        "favorite_genres": [{"genre": g, "count": c} for g, c in favorite_genres],
    }


def get_series_progress_tool(content_hash: str, request=None):
    """
    Get user's progress in a TV series with smart summary.

    Args:
        content_hash: Hash of the Content/Media to check progress
        request: Authenticated Django request (passed by execute_tool)

    Returns:
        Progress summary with last watched episode and context
    """

    if not request or not request.user.is_authenticated:
        return {"error": "User must be authenticated"}

    user = request.user

    # Try to find Content or Media
    series = None
    episodes = []

    try:
        content = Content.objects.get(hash=content_hash, hidden=False)
        series = content
        # Get all media under this content, then all seasons, then all episodes
        media_list = Media.objects.filter(content=content, hidden=False)
        seasons = Season.objects.filter(media__in=media_list, hidden=False)
        episodes = list(
            Episode.objects.filter(season__in=seasons, hidden=False).order_by(
                "season__number", "number"
            )
        )
    except Content.DoesNotExist:
        try:
            media = Media.objects.get(hash=content_hash, hidden=False)
            series = media
            # Get all seasons under this media, then all episodes
            seasons = Season.objects.filter(media=media, hidden=False)
            episodes = list(
                Episode.objects.filter(season__in=seasons, hidden=False).order_by(
                    "season__number", "number"
                )
            )
        except Media.DoesNotExist:
            return {"error": "Series not found"}

    if not episodes:
        return {"error": "No episodes found for this series"}

    # Get user's progress (episodes only)
    progress_list = (
        Progress.objects.filter(user=user, episode__isnull=False, episode__in=episodes)
        .select_related("episode", "episode__season")
        .order_by("-modified_date")
    )

    series_name = series.title if hasattr(series, "title") else series.name

    if not progress_list.exists():
        return {
            "series_title": series_name,
            "status": "not_started",
            "message": f"You haven't started watching {series_name} yet.",
            "next_episode": {
                "title": episodes[0].title,
                "season": episodes[0].season.number,
                "episode": episodes[0].number,
                "hash": episodes[0].hash,
            },
        }

    # Find last watched episode
    last_progress = progress_list.first()
    last_episode = last_progress.episode

    if not last_episode:
        return {"error": "Could not determine last watched episode"}

    # Check if completed (watched >90%)
    is_completed = False
    if last_episode.duration:
        # Episode.duration is already stored in seconds.
        duration_seconds = last_episode.duration
        completion_percentage = (
            (last_progress.time / duration_seconds) * 100 if duration_seconds > 0 else 0
        )
        is_completed = completion_percentage >= 90

    # Find next episode
    try:
        episode_index = episodes.index(last_episode)
        next_episode = (
            episodes[episode_index + 1] if episode_index + 1 < len(episodes) else None
        )
    except ValueError:
        next_episode = None

    # Count watched episodes (>90% completion)
    watched_count = 0
    for p in progress_list:
        if p.episode and p.episode.duration:
            duration_seconds = p.episode.duration
            completion_percentage = (
                (p.time / duration_seconds) * 100 if duration_seconds > 0 else 0
            )
            if completion_percentage >= 90:
                watched_count += 1

    result = {
        "series_title": series_name,
        "last_watched": {
            "title": last_episode.title,
            "season": last_episode.season.number,
            "episode": last_episode.number,
            "description": last_episode.description[:150]
            if last_episode.description
            else "",
            "completed": is_completed,
        },
        "total_episodes": len(episodes),
        "watched_count": watched_count,
    }

    if next_episode:
        result["next_episode"] = {
            "title": next_episode.title,
            "season": next_episode.season.number,
            "episode": next_episode.number,
            "description": next_episode.description[:150]
            if next_episode.description
            else "",
            "hash": next_episode.hash,
            "url": f"/player/{next_episode.hash}",
        }
        result["status"] = "in_progress"
    else:
        result["status"] = "completed"
        result["message"] = f"You've finished watching {series_name}!"

    return result


def smart_watchlist_tool(action: str, movie_hash: str = "", request=None):
    """
    Smart watchlist management with AI-powered suggestions.

    Args:
        action: Action to perform (add, remove, view, suggest_similar, clean_old)
        movie_hash: Movie hash for add/remove actions
        request: Authenticated Django request (passed by execute_tool)

    Returns:
        Result of the action
    """

    if not request or not request.user.is_authenticated:
        return {"error": "User must be authenticated"}

    user = request.user

    if action == "add":
        if not movie_hash:
            return {"error": "movie_hash required for add action"}

        try:
            movie = Movie.objects.get(hash=movie_hash, hidden=False)
            watchlist, created = WatchList.objects.get_or_create(user=user, movie=movie)

            return {
                "success": True,
                "message": f"{'Added' if created else 'Already in'} watchlist: {movie.title}",
                "movie": {
                    "title": movie.title,
                    "hash": movie.hash,
                },
            }
        except Movie.DoesNotExist:
            return {"error": "Movie not found"}

    elif action == "remove":
        if not movie_hash:
            return {"error": "movie_hash required for remove action"}

        try:
            movie = Movie.objects.get(hash=movie_hash, hidden=False)
            deleted = WatchList.objects.filter(user=user, movie=movie).delete()[0]

            return {
                "success": True,
                "message": f"{'Removed from' if deleted > 0 else 'Not in'} watchlist: {movie.title}",
            }
        except Movie.DoesNotExist:
            return {"error": "Movie not found"}

    elif action == "view":
        watchlist = WatchList.objects.filter(user=user).order_by("-created_date")[:20]

        return {
            "total_items": watchlist.count(),
            "items": [
                {
                    "title": item.movie.title,
                    "hash": item.movie.hash,
                    "url": f"/player/{item.movie.hash}",
                    "genres": [g.name for g in item.movie.genre.all()[:3]],
                    "added_date": item.created_date.strftime("%Y-%m-%d"),
                }
                for item in watchlist
            ],
        }

    elif action == "suggest_similar":
        # Find movies similar to those in watchlist
        watchlist = WatchList.objects.filter(user=user)

        if not watchlist.exists():
            return {"error": "Watchlist is empty"}

        # Get genres from watchlist movies
        genre_counts = {}
        for item in watchlist:
            for genre in item.movie.genre.all():
                genre_counts[genre.name] = genre_counts.get(genre.name, 0) + 1

        top_genres = sorted(genre_counts.items(), key=lambda x: x[1], reverse=True)[:2]

        if not top_genres:
            return {"error": "Could not determine preferences"}

        # Search for similar movies
        genre_names = ",".join([g[0] for g in top_genres])
        similar = advanced_search_tool(
            query="",
            genres=genre_names,
            tags="",
            ordering="-views",
            content_types="movie",
            user=user,
        )

        # Filter out movies already in watchlist
        watchlist_hashes = set(item.movie.hash for item in watchlist)
        suggestions = [m for m in similar if m["hash"] not in watchlist_hashes][:5]

        return {
            "message": f"Based on your watchlist preferences ({', '.join([g[0] for g in top_genres])})",
            "suggestions": suggestions,
        }

    elif action == "clean_old":
        # Remove old items (added more than 6 months ago)
        from datetime import datetime, timedelta

        six_months_ago = datetime.now() - timedelta(days=180)

        deleted = WatchList.objects.filter(
            user=user, created_date__lt=six_months_ago
        ).delete()[0]

        return {
            "success": True,
            "message": f"Removed {deleted} old items from watchlist (added more than 6 months ago)",
        }

    return {"error": f"Unknown action: {action}"}


# ---------------------------------------------------------------------------
# Discovery tools — thin, LLM-friendly wrappers over core.discovery.
# The discovery module returns full home-feed payloads; the agent only needs
# enough to narrate a recommendation, so these trim aggressively. Tools that
# should trigger the chat's auto-navigation expose `url` at the top level,
# matching the search tools' convention.
# ---------------------------------------------------------------------------

def _discovery_item(item: dict, extra_keys=()) -> dict:
    """Compact a home-feed style item down to what the LLM needs."""
    duration = item.get("duration") or 0
    date = item.get("date") or ""
    compact = {
        "title": item.get("title"),
        "hash": item.get("hash"),
        "url": f"/player/{item.get('hash')}",
        "year": str(date)[:4] if date else None,
        "duration": f"{int(duration // 60)} min" if duration else None,
        "genres": [g.get("name") for g in (item.get("genre") or [])][:4],
    }
    for key in extra_keys:
        if key in item:
            compact[key] = item[key]
    return compact


def surprise_me_tool(user, mood: str = "", hidden: bool = False):
    """One daily pick with a reason. Navigates the user straight to it."""
    from core.discovery import surprise_pick

    hidden_mode = _resolve_hidden_mode(user, hidden)
    result = surprise_pick(user, hidden_mode=hidden_mode)
    if not result or not result.get("pick"):
        return {"error": "No surprise available right now"}

    payload = _discovery_item(result["pick"])
    payload["reason"] = result.get("reason")
    payload["reason_tag"] = result.get("reason_tag")
    if mood:
        payload["mood"] = mood
    return payload


def get_hidden_gems_tool(user, limit: int = 5, hidden: bool = False):
    """Well-rated titles almost nobody in the library has opened."""
    from core.discovery import hidden_gems

    hidden_mode = _resolve_hidden_mode(user, hidden)
    limit = max(1, min(int(limit or 5), 10))
    items = hidden_gems(user, hidden_mode=hidden_mode, limit=limit)
    if not items:
        return {"error": "No hidden gems available right now"}
    return [
        _discovery_item(item, extra_keys=("tmdb_rating", "reason"))
        for item in items
    ]


def get_coverage_stats_tool(user, hidden: bool = False):
    """How much of the library the user has actually explored."""
    from core.discovery import coverage

    hidden_mode = _resolve_hidden_mode(user, hidden)
    stats = coverage(user, hidden_mode=hidden_mode)
    overall = stats.get("overall") or {}
    return {
        "overall_pct": round(overall.get("pct") or 0, 1),
        "seen": overall.get("seen") or 0,
        "total": overall.get("total") or 0,
        "libraries": [
            {"label": lib.get("label"), "pct": round(lib.get("pct") or 0, 1)}
            for lib in (stats.get("libraries") or [])
        ],
        "least_explored_genres": [
            {"name": genre.get("name"), "pct": round(genre.get("pct") or 0, 1)}
            for genre in (stats.get("least_explored_genres") or [])
        ],
    }


def get_explore_deck_tool(user, limit: int = 5, hidden: bool = False):
    """A few unexplored titles, each with the reason it was surfaced."""
    from core.discovery import explore_deck

    hidden_mode = _resolve_hidden_mode(user, hidden)
    limit = max(1, min(int(limit or 5), 10))
    items = explore_deck(user, hidden_mode=hidden_mode, limit=limit)
    if not items:
        return {"error": "Nothing left to explore right now"}
    return [_discovery_item(item, extra_keys=("deck_reason",)) for item in items]


# Define available tools for the agent
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "advanced_search",
            "description": """
            Powerful search tool across the ENTIRE catalog: movies, episodes, shows (media), and content categories.
            Supports genres, actors/directors (tags), free text search, and sorting.

            Use this for ANY search request:
            - "action movies" → advanced_search(genres="Action")
            - "action comedies" → advanced_search(genres="Action,Comedy")
            - "Brad Pitt movies" → advanced_search(tags="Brad Pitt")
            - "action movies with Brad Pitt" → advanced_search(genres="Action", tags="Brad Pitt")
            - "new sci-fi films" → advanced_search(genres="Sci-Fi", ordering="-created_date")
            - "inception" → advanced_search(query="inception")
            - "most viewed action films" → advanced_search(genres="Action", ordering="-views")
            - "shortest comedies" → advanced_search(genres="Comedy", ordering="duration")
            - "find yuyu hakusho series" → advanced_search(query="yuyu hakusho", content_types="media,content,episode")

            ALL filters work together with AND logic (must match all criteria).
            Returns up to 20 results with hash + URL for navigation.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Free text search in movie titles and descriptions (e.g., 'inception', 'space adventure'). Leave empty if filtering by genre/tag only.",
                    },
                    "genres": {
                        "type": "string",
                        "description": "Comma-separated genre names (e.g., 'Action', 'Action,Drama', 'Sci-Fi'). Case-insensitive partial match. Leave empty for all genres.",
                    },
                    "tags": {
                        "type": "string",
                        "description": "Comma-separated actor/director names (e.g., 'Brad Pitt', 'Tom Hanks,Steven Spielberg'). Case-insensitive partial match. Leave empty to not filter by cast.",
                    },
                    "ordering": {
                        "type": "string",
                        "description": "Sort results. Options: 'relevance' (best match), 'title' (A-Z), '-title' (Z-A), 'date' (oldest release), '-date' (newest release), 'created_date' (oldest added), '-created_date' (newest added), 'views' (least viewed), '-views' (most viewed), 'duration' (shortest), '-duration' (longest). If omitted: relevance for text searches; newest for broad browsing.",
                        "enum": [
                            "relevance",
                            "title",
                            "-title",
                            "date",
                            "-date",
                            "created_date",
                            "-created_date",
                            "views",
                            "-views",
                            "duration",
                            "-duration",
                        ],
                    },
                    "content_types": {
                        "type": "string",
                        "description": "Optional comma-separated target types: movie, episode, media, content. Leave empty to search everything.",
                    },
                    "hidden": {
                        "type": "boolean",
                        "description": "Superuser-only. true searches only hidden=True catalog. Regular users always search hidden=False.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_genres",
            "description": "List available genres. Use this ONLY when user wants to browse/see all genres, NOT for finding movies. For finding movies by genre, use advanced_search instead.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Filter genre list by name (e.g., 'action'). Leave empty for all genres.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_tags",
            "description": "List available actors/directors (tags). Use this ONLY when user wants to browse/see all actors, NOT for finding movies. For finding movies by actor/director, use advanced_search instead.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Filter actor/director list by name (e.g., 'Brad'). Leave empty for all.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_shows",
            "description": "Search for TV shows/series. Use this for queries about shows, series, or episodes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query for TV shows (e.g., 'breaking bad', 'comedy series')",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate_to",
            "description": "Navigate user to a specific page. Use this AFTER getting hash/URL from search tools. For movies/episodes: /player/{hash}. For shows: /media/{hash}. For categories: /content/{hash}.",
            "parameters": {
                "type": "object",
                "properties": {
                    "destination": {
                        "type": "string",
                        "description": "Exact path to navigate (e.g., '/player/abc123', '/genre/def456')",
                    }
                },
                "required": ["destination"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_movie_info",
            "description": """
            Get detailed information about the movie currently being watched by the user.

            WHEN TO USE:
            - User asks about 'this movie', 'this film', 'what I'm watching'
            - Questions like 'what year is this?', 'who is in this?', 'what genre is this?'
            - Any reference to the current/active movie in the player

            EXAMPLES:
            - "What year is this movie?" → get_current_movie_info()
            - "Who stars in this film?" → get_current_movie_info()
            - "What's this movie about?" → get_current_movie_info()

            Returns complete movie details including title, year, cast, genres, description.
            Only works when user is actively watching a movie (in /player/ page).
            """,
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fuzzy_search_catalog",
            "description": """
            Fuzzy/approximate search across the FULL catalog (movies, episodes, shows, and content categories).

            WHEN TO USE:
            - User misspells titles or uses approximate names
            - Strict advanced_search returns empty
            - User asks by rough memory ("something like...", typo-heavy queries)

            EXAMPLES:
            - "ticanic" → fuzzy_search_catalog(query="ticanic")
            - "yuyu hakushow" → fuzzy_search_catalog(query="yuyu hakushow")
            - "super pig episoed" → fuzzy_search_catalog(query="super pig episoed")
            - "only series with typo" → fuzzy_search_catalog(query="breking bad", content_types="media,content,episode")

            Returns best matches sorted by similarity score.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search term with possible typos/approximations.",
                    },
                    "threshold": {
                        "type": "number",
                        "description": "Minimum similarity score 0.0-1.0 (default 0.56). Lower = more lenient.",
                    },
                    "content_types": {
                        "type": "string",
                        "description": "Optional comma-separated target types: movie, episode, media, content.",
                    },
                    "hidden": {
                        "type": "boolean",
                        "description": "Superuser-only. true searches only hidden=True catalog.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fuzzy_search_movies",
            "description": """
            Legacy movie-only fuzzy search.
            Prefer fuzzy_search_catalog for full-catalog typo-tolerant search.

            WHEN TO USE:
            - User misspells movie titles (e.g., 'titanik' instead of 'titanic')
            - Partial or vague movie names (e.g., 'that boat movie that sinks')
            - When advanced_search returns no results
            - User says 'I think it's called...' or 'something like...'

            EXAMPLES:
            - "titanik" → fuzzy_search_movies(query="titanik")
            - "inception or something" → fuzzy_search_movies(query="inception")
            - "bat man dark night" → fuzzy_search_movies(query="bat man dark night")

            Returns movies sorted by similarity score (most similar first).
            Better than advanced_search for handling typos and approximate matches.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search term (can contain typos or be approximate)",
                    },
                    "threshold": {
                        "type": "number",
                        "description": "Minimum similarity score 0.0-1.0 (default 0.6). Lower = more lenient matching.",
                    },
                    "hidden": {
                        "type": "boolean",
                        "description": "Superuser-only. true searches only hidden=True catalog.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_series",
            "description": """
            Search for TV series, shows, and content (like "Super Pig", "Breaking Bad", etc.).
            Uses fuzzy matching to find series even with typos.

            WHEN TO USE:
            - User asks for TV shows, series, or episodes
            - Searches for content like "super pig", "anime", "tv shows"
            - When advanced_search returns no results for series names

            EXAMPLES:
            - "super pig" → search_series(query="super pig")
            - "breaking bad" → search_series(query="breaking bad")
            - "find anime" → search_series(query="anime")

            Returns series with links to their detail pages and first episodes.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The series/show name to search for",
                    },
                    "threshold": {
                        "type": "number",
                        "description": "Minimum similarity score 0.0-1.0 (default 0.5). Lower = more lenient matching.",
                    },
                    "hidden": {
                        "type": "boolean",
                        "description": "Superuser-only. true searches only hidden=True catalog.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_playlist",
            "description": """
            Create a new private playlist for the user with optional movies.

            EASY WAY - Use genres parameter to auto-populate:
            - Just pass the genre name and count, the tool will find and add the movies automatically!
            - No need to call advanced_search first

            WHEN TO USE:
            - User asks to create a playlist
            - User says "make a playlist with X movies"
            - User wants to organize movies into collections

            EXAMPLES:
            Empty playlist:
            - "Create a playlist called My Favorites" →
              create_playlist(name="My Favorites")

            Playlist with movies by genre (EASIEST):
            - "Create action playlist with 5 movies" →
              create_playlist(name="Action Favorites", genres="Action", count=5)

            - "Create romance playlist with 4 movies" →
              create_playlist(name="Romantic Favorites", genres="Romance", count=4)

            Playlist with specific movie hashes:
            - If you already have specific movie hashes from a search →
              create_playlist(name="Custom", movie_hashes=["hash1", "hash2"])

            TIP: Use the genres parameter when user requests movies by genre - it's automatic!
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "The name of the playlist to create",
                    },
                    "movie_hashes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional: List of specific movie hashes to add",
                    },
                    "genres": {
                        "type": "string",
                        "description": "Optional: Genre to auto-populate playlist (e.g., 'Action', 'Romance', 'Drama'). Tool will automatically find and add top movies from this genre.",
                    },
                    "count": {
                        "type": "integer",
                        "description": "Optional: Number of movies to add when using genres parameter (default 5)",
                    },
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mood_recommendation",
            "description": """
            Recommend movies based on the user's mood, context, and situation.

            WHEN TO USE:
            - User describes how they're feeling
            - User mentions an occasion or context
            - User asks for something to match a specific mood

            EXAMPLES:
            - "I want something relaxing" → mood_recommendation(mood="relaxing")
            - "I need a good laugh" → mood_recommendation(mood="funny")
            - "Something exciting for movie night with friends" → mood_recommendation(mood="exciting", context="friends")
            - "Short comedy for after work" → mood_recommendation(mood="funny", duration="short", context="after_work")

            MOODS: relaxing, funny, tense, romantic, exciting, sad, inspirational
            DURATION: short (<90min), medium (90-120min), long (>120min), any
            CONTEXT: after_work, family, date_night, alone, friends
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "mood": {
                        "type": "string",
                        "description": "User's mood or desired feeling",
                        "enum": [
                            "relaxing",
                            "funny",
                            "tense",
                            "romantic",
                            "exciting",
                            "sad",
                            "inspirational",
                        ],
                    },
                    "duration": {
                        "type": "string",
                        "description": "Preferred movie duration",
                        "enum": ["short", "medium", "long", "any"],
                    },
                    "context": {
                        "type": "string",
                        "description": "Viewing context or occasion",
                    },
                },
                "required": ["mood"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_movies",
            "description": """
            Compare multiple movies to help the user decide which one to watch.

            WHEN TO USE:
            - User asks "should I watch X or Y?"
            - User wants help deciding between movies
            - User asks "which is better: movie1 vs movie2"

            EXAMPLES:
            - "Should I watch Inception or The Matrix?" →
              First search for both movies, then compare_movies(movie_hashes=["hash1", "hash2"])

            - "Which is better: Godfather or Goodfellas?" →
              First search for both, then compare_movies(movie_hashes=["hash1", "hash2"])

            Returns comparison with ratings, duration, genres, and a recommendation.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "movie_hashes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of 2-3 movie hashes to compare",
                    },
                },
                "required": ["movie_hashes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_by_person",
            "description": """
            Find movies featuring a specific actor, director, or crew member.

            WHEN TO USE:
            - User asks for movies with a specific actor
            - User wants to see films by a director
            - User searches by person name

            EXAMPLES:
            - "Show me Brad Pitt movies" → find_by_person(person_name="Brad Pitt")
            - "What movies has Tom Hanks been in?" → find_by_person(person_name="Tom Hanks")
            - "Films directed by Christopher Nolan" → find_by_person(person_name="Christopher Nolan")

            NOTE: This searches in movie tags which include cast and crew.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "person_name": {
                        "type": "string",
                        "description": "Name of the actor, director, or person to search for",
                    },
                    "role": {
                        "type": "string",
                        "description": "Type of role (optional)",
                        "enum": ["actor", "director", "any"],
                    },
                },
                "required": ["person_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_watch_stats",
            "description": """
            Get the user's viewing statistics and patterns.

            WHEN TO USE:
            - User asks about their watch history
            - User wants to know their viewing patterns
            - User asks "what have I watched?"

            EXAMPLES:
            - "What have I watched recently?" → get_watch_stats()
            - "Show me my viewing stats" → get_watch_stats()
            - "What's my favorite genre?" → get_watch_stats()

            Returns total movies watched, watch time, favorite genres, and movies in progress.
            """,
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_series_progress",
            "description": """
            Get the user's progress in a TV series with smart summary.

            WHEN TO USE:
            - User asks "where was I?" in a series
            - User wants to know which episode to watch next
            - User asks about their progress in a show

            EXAMPLES:
            - "Where was I in Breaking Bad?" → First search for the series, then get_series_progress(content_hash="...")
            - "What episode am I on?" → get_series_progress(content_hash="...")
            - "Remind me what happened last time" → get_series_progress(content_hash="...")

            Returns last watched episode, next episode, and progress summary.
            NOTE: First use search_series to find the content_hash, then call this tool.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "content_hash": {
                        "type": "string",
                        "description": "Hash of the Content or Media (series) to check progress",
                    },
                },
                "required": ["content_hash"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "smart_watchlist",
            "description": """
            Smart watchlist management with AI-powered suggestions.

            WHEN TO USE:
            - User wants to add/remove movies from watchlist
            - User asks "what's in my watchlist?"
            - User wants suggestions based on watchlist
            - User wants to clean old items

            EXAMPLES:
            - "Add Inception to my watchlist" → First search for movie, then smart_watchlist(action="add", movie_hash="...")
            - "Show my watchlist" → smart_watchlist(action="view")
            - "Suggest movies like those in my watchlist" → smart_watchlist(action="suggest_similar")
            - "Clean my watchlist" → smart_watchlist(action="clean_old")

            ACTIONS: add, remove, view, suggest_similar, clean_old
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "Action to perform",
                        "enum": [
                            "add",
                            "remove",
                            "view",
                            "suggest_similar",
                            "clean_old",
                        ],
                    },
                    "movie_hash": {
                        "type": "string",
                        "description": "Movie hash (required for add/remove actions)",
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "surprise_me",
            "description": """
            Pick ONE title for the user and explain why, then take them straight to it.

            Use this when the user cannot decide:
            - "I don't know what to watch"
            - "surprise me" / "pick something for me"
            - "me sugere algo"

            The pick is stable for the whole day, so asking twice returns the same title.
            Returns a single object with title/hash/url/reason — mention the reason.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "mood": {
                        "type": "string",
                        "description": "Optional mood hint mentioned by the user",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_hidden_gems",
            "description": """
            Well-rated titles in the library that almost nobody has opened.

            Use when the user asks what they are missing, wants something
            off the beaten path, or asks for "hidden gems"/"joias escondidas".
            Returns a list with title/hash/url/tmdb_rating/reason.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "How many titles to return (1-10, default 5)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_coverage_stats",
            "description": """
            How much of the library the user has actually explored, per library
            and per genre.

            Use when the user asks "how much have I watched?", "what am I
            missing?", "quanto do catálogo eu já vi?", or when you want to
            justify a recommendation with an unexplored genre.
            Returns overall_pct/seen/total plus per-library and least-explored genres.
            """,
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_explore_deck",
            "description": """
            A handful of titles the user has never opened, sampled across
            genres and decades, each with the reason it was surfaced.

            Use when the user wants options to browse rather than one pick:
            "show me something new", "what should I explore?", "quero explorar".
            Returns a list with title/hash/url/deck_reason.
            """,
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "How many titles to return (1-10, default 5)",
                    },
                },
                "required": [],
            },
        },
    },
]


def execute_tool(
    tool_name: str,
    arguments: dict,
    user,
    current_movie_hash: str = None,
    request=None,
):
    """
    Execute a tool function by name.

    ``request`` is passed explicitly to tools that act on behalf of the
    authenticated user (playlists, stats, series progress, watchlist).
    """
    if tool_name == "advanced_search":
        return advanced_search_tool(
            query=arguments.get("query", ""),
            genres=arguments.get("genres", ""),
            tags=arguments.get("tags", ""),
            ordering=arguments.get("ordering", "relevance"),
            content_types=arguments.get("content_types", ""),
            hidden=arguments.get("hidden", False),
            user=user,
        )
    elif tool_name == "search_genres":
        return search_genres_tool(arguments.get("query", ""))
    elif tool_name == "search_tags":
        return search_tags_tool(arguments.get("query", ""))
    elif tool_name == "search_shows":
        return search_shows_tool(arguments.get("query", ""), user=user)
    elif tool_name == "navigate_to":
        return navigate_to_tool(arguments.get("destination", "home"))
    elif tool_name == "get_current_movie_info":
        return get_current_movie_info_tool(current_movie_hash)
    elif tool_name == "fuzzy_search_movies":
        return fuzzy_search_movies_tool(
            query=arguments.get("query", ""),
            threshold=arguments.get("threshold", 0.6),
            user=user,
            hidden=arguments.get("hidden", False),
        )
    elif tool_name == "fuzzy_search_catalog":
        return fuzzy_search_catalog_tool(
            query=arguments.get("query", ""),
            threshold=arguments.get("threshold", 0.56),
            content_types=arguments.get("content_types", ""),
            user=user,
            hidden=arguments.get("hidden", False),
        )
    elif tool_name == "search_series":
        return search_series_tool(
            query=arguments.get("query", ""),
            threshold=arguments.get("threshold", 0.5),
            user=user,
            hidden=arguments.get("hidden", False),
        )
    elif tool_name == "create_playlist":
        return create_playlist_tool(
            name=arguments.get("name", ""),
            movie_hashes=arguments.get("movie_hashes"),
            genres=arguments.get("genres", ""),
            count=arguments.get("count", 5),
            request=request,
        )
    elif tool_name == "mood_recommendation":
        return mood_recommendation_tool(
            mood=arguments.get("mood", ""),
            duration=arguments.get("duration", "any"),
            context=arguments.get("context", ""),
        )
    elif tool_name == "compare_movies":
        return compare_movies_tool(
            movie_hashes=arguments.get("movie_hashes", []),
        )
    elif tool_name == "find_by_person":
        return find_by_person_tool(
            person_name=arguments.get("person_name", ""),
            role=arguments.get("role", "any"),
        )
    elif tool_name == "get_watch_stats":
        return get_watch_stats_tool(request=request)
    elif tool_name == "get_series_progress":
        return get_series_progress_tool(
            content_hash=arguments.get("content_hash", ""),
            request=request,
        )
    elif tool_name == "smart_watchlist":
        return smart_watchlist_tool(
            action=arguments.get("action", ""),
            movie_hash=arguments.get("movie_hash", ""),
            request=request,
        )
    elif tool_name == "surprise_me":
        return surprise_me_tool(
            user,
            mood=arguments.get("mood", ""),
            hidden=arguments.get("hidden", False),
        )
    elif tool_name == "get_hidden_gems":
        return get_hidden_gems_tool(
            user,
            limit=arguments.get("limit", 5),
            hidden=arguments.get("hidden", False),
        )
    elif tool_name == "get_coverage_stats":
        return get_coverage_stats_tool(
            user, hidden=arguments.get("hidden", False)
        )
    elif tool_name == "get_explore_deck":
        return get_explore_deck_tool(
            user,
            limit=arguments.get("limit", 5),
            hidden=arguments.get("hidden", False),
        )
    # Keep old tools for backward compatibility
    elif tool_name == "search_movies":
        return search_movies_tool(arguments.get("query", ""), user)
    elif tool_name == "recommend_movies":
        return recommend_movies_tool(arguments.get("query", ""), user)
    return None
