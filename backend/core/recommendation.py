"""
Movie Recommendation Engine (V2)
Hybrid recommendation with reason tags and diversity-aware ranking.

Strategies:
1. Collaborative filtering (similar users)
2. Content-based matching (genres/tags)
3. Interaction-signal affinity (UserInteractionSignal with time decay)
4. Freshness and popularity balancing
5. Diversity-aware reranking
"""

import math
from collections import Counter
from typing import Dict, List, Optional, Set

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import Count, F, Q, prefetch_related_objects
from django.utils import timezone

from core.visibility import filter_visible, resolve_hidden_mode
from core.models import Episode, Genre, Media, Movie, Progress, Tag, UserInteractionSignal, ViewingPreference, WatchList


class RecommendationEngine:
    """Engine for generating personalized movie recommendations"""

    # Interaction signals consumed by the engine (all others are ignored).
    SIGNAL_WEIGHTS = {
        "watch_completed": 3.0,
        "watchlist_add": 2.0,
        "deck_like": 1.5,
        "play_start": 1.0,
        "deck_skip": -1.0,
    }
    SIGNAL_HALF_LIFE_DAYS = 30.0
    SIGNAL_MAX_ROWS = 1000
    DECK_SKIP_PENALTY_WINDOW_DAYS = 14
    DECK_SKIP_PENALTY = 1.0
    TAG_AFFINITY_WEIGHT = 0.5

    # Combined score weights. When the user has no usable signals the
    # "signal" weight is dropped and the rest is renormalized, which keeps
    # the ranking ~identical to the pre-signal engine.
    RANKED_WEIGHTS = {
        "collab": 0.34,
        "content": 0.24,
        "signal": 0.20,
        "fresh": 0.14,
        "popular": 0.08,
    }
    RECENT_WEIGHTS = {
        "fresh": 0.45,
        "overlap": 0.30,
        "signal": 0.15,
        "popular": 0.10,
    }

    def __init__(self, user, limit=10, request=None):
        self.user = user
        self.limit = limit
        self.is_superuser = user.is_superuser
        self.request = request
        self._signal_profile = None

    def _get_hidden_filter(self, queryset):
        """
        Filter hidden movies based on user permissions and hidden parameter.

        Rules:
        - Superusers with ?hidden=true: see ONLY hidden=True content
        - Superusers with ?hidden=false: see ONLY hidden=False content
        - Regular users: ALWAYS see ONLY hidden=False content
        """
        return filter_visible(queryset, self.request)

    def _get_user_movie_history(self) -> Set[int]:
        """Get all movies user has interacted with (progress + watchlist)."""
        watched_ids = list(
            Progress.objects.filter(user=self.user, movie__hidden=resolve_hidden_mode(self.request)).values_list(
                "movie__id", flat=True
            )
        )
        watchlist_ids = list(
            WatchList.objects.filter(user=self.user, movie__hidden=resolve_hidden_mode(self.request)).values_list(
                "movie__id", flat=True
            )
        )
        return set(watched_ids + watchlist_ids)

    def _normalize(self, values: Dict[int, float]) -> Dict[int, float]:
        """Normalize score map to 0..1."""
        if not values:
            return {}
        max_value = max(values.values())
        if max_value <= 0:
            return {k: 0.0 for k in values}
        return {k: v / max_value for k, v in values.items()}

    def _get_preference_ids(self, movie_ids: Set[int]):
        """Return user preference ids and counts for genres/tags."""
        if not movie_ids:
            return [], [], Counter(), Counter()

        genre_counts = Counter(
            Genre.objects.filter(movie__id__in=movie_ids)
            .values_list("id", flat=True)
            .distinct()
        )
        tag_counts = Counter(
            Tag.objects.filter(movie__id__in=movie_ids)
            .values_list("id", flat=True)
            .distinct()
        )

        genre_ids = list(genre_counts.keys())
        tag_ids = list(tag_counts.keys())
        return genre_ids, tag_ids, genre_counts, tag_counts

    @staticmethod
    def _renormalized_weights(weights: Dict[str, float], drop: Optional[str] = None) -> Dict[str, float]:
        """Return weights, optionally dropping one term and renormalizing to 1."""
        if drop is None or drop not in weights:
            return dict(weights)
        remaining = {key: value for key, value in weights.items() if key != drop}
        total = sum(remaining.values())
        if total <= 0:
            return remaining
        return {key: value / total for key, value in remaining.items()}

    def _get_signal_profile(self) -> Dict:
        """
        Aggregate the user's interaction signals with exponential time decay.

        Returns a dict with:
        - has_signals: bool
        - movie_weights: {movie_id: decayed signed weight}
        - genre_affinity / tag_affinity: {id: signed affinity}
        - recent_skip_ids: movies with a deck_skip in the penalty window
        """
        if self._signal_profile is not None:
            return self._signal_profile

        now = timezone.now()
        rows = (
            UserInteractionSignal.objects.filter(
                user=self.user,
                movie__hidden=resolve_hidden_mode(self.request),
                signal_type__in=list(self.SIGNAL_WEIGHTS.keys()),
            )
            .values_list("movie_id", "signal_type", "created_date")
            .order_by("-created_date")[: self.SIGNAL_MAX_ROWS]
        )

        movie_weights: Dict[int, float] = {}
        recent_skip_ids: Set[int] = set()
        for movie_id, signal_type, created_date in rows:
            age_days = max((now - created_date).total_seconds() / 86400.0, 0.0)
            decay = math.pow(0.5, age_days / self.SIGNAL_HALF_LIFE_DAYS)
            movie_weights[movie_id] = (
                movie_weights.get(movie_id, 0.0) + self.SIGNAL_WEIGHTS[signal_type] * decay
            )
            if signal_type == "deck_skip" and age_days <= self.DECK_SKIP_PENALTY_WINDOW_DAYS:
                recent_skip_ids.add(movie_id)

        # One current vote per title. Changing a vote never accumulates duplicate events.
        for movie_id, rating, favorite in ViewingPreference.objects.filter(
            user=self.user, movie__hidden=resolve_hidden_mode(self.request)
        ).exclude(rating=0, favorite=False).values_list("movie_id", "rating", "favorite"):
            movie_weights[movie_id] = movie_weights.get(movie_id, 0) + rating * 2 + int(favorite)
            if rating < 0:
                recent_skip_ids.add(movie_id)
            elif rating > 0:
                recent_skip_ids.discard(movie_id)

        genre_affinity: Dict[int, float] = {}
        tag_affinity: Dict[int, float] = {}
        if movie_weights:
            genre_rows = Movie.genre.through.objects.filter(
                movie_id__in=movie_weights.keys()
            ).values_list("movie_id", "genre_id")
            for movie_id, genre_id in genre_rows:
                genre_affinity[genre_id] = (
                    genre_affinity.get(genre_id, 0.0) + movie_weights[movie_id]
                )

            tag_rows = Movie.tag.through.objects.filter(
                movie_id__in=movie_weights.keys()
            ).values_list("movie_id", "tag_id")
            for movie_id, tag_id in tag_rows:
                tag_affinity[tag_id] = (
                    tag_affinity.get(tag_id, 0.0) + movie_weights[movie_id]
                )

        # Limit the effect of several votes on the same series.
        series_weights = Counter()
        for series_id, rating, favorite in ViewingPreference.objects.filter(
            user=self.user, episode__in=filter_visible(Episode.objects.all(), self.request)
        ).exclude(rating=0, favorite=False).values_list("episode__season__media_id", "rating", "favorite"):
            series_weights[series_id] += rating * 2 + int(favorite)
        if series_weights:
            for series in filter_visible(Media.objects.filter(pk__in=series_weights), self.request).prefetch_related(
                "genre", "tag"
            ):
                weight = max(-3, min(3, series_weights[series.pk]))
                for genre in series.genre.all():
                    genre_affinity[genre.pk] = genre_affinity.get(genre.pk, 0) + weight
                for tag in series.tag.all():
                    tag_affinity[tag.pk] = tag_affinity.get(tag.pk, 0) + weight

        self._signal_profile = {
            "has_signals": bool(movie_weights or genre_affinity or tag_affinity),
            "movie_weights": movie_weights,
            "genre_affinity": genre_affinity,
            "tag_affinity": tag_affinity,
            "recent_skip_ids": recent_skip_ids,
        }
        return self._signal_profile

    def _get_signal_scores(self, candidate_ids: Set[int]) -> Dict[int, float]:
        """
        Score candidates by weighted genre/tag affinity overlap.

        Scores are normalized to [-1, 1] by max absolute affinity; movies
        with a recent deck_skip take an additional direct penalty.
        """
        profile = self._get_signal_profile()
        if not profile["has_signals"] or not candidate_ids:
            return {}

        genre_affinity = profile["genre_affinity"]
        tag_affinity = profile["tag_affinity"]
        raw: Dict[int, float] = {}

        if genre_affinity:
            genre_rows = Movie.genre.through.objects.filter(
                movie_id__in=candidate_ids, genre_id__in=genre_affinity.keys()
            ).values_list("movie_id", "genre_id")
            for movie_id, genre_id in genre_rows:
                raw[movie_id] = raw.get(movie_id, 0.0) + genre_affinity[genre_id]

        if tag_affinity:
            tag_rows = Movie.tag.through.objects.filter(
                movie_id__in=candidate_ids, tag_id__in=tag_affinity.keys()
            ).values_list("movie_id", "tag_id")
            for movie_id, tag_id in tag_rows:
                raw[movie_id] = raw.get(movie_id, 0.0) + self.TAG_AFFINITY_WEIGHT * tag_affinity[tag_id]

        max_abs = max((abs(value) for value in raw.values()), default=0.0)
        if max_abs > 0:
            scores = {key: value / max_abs for key, value in raw.items()}
        else:
            scores = {key: 0.0 for key in raw}

        for movie_id in profile["recent_skip_ids"]:
            if movie_id in candidate_ids:
                scores[movie_id] = scores.get(movie_id, 0.0) - self.DECK_SKIP_PENALTY

        return scores

    def get_collaborative_recommendations(self) -> List[Movie]:
        """Backward-compatible collaborative recommendations list."""
        ranked = self.get_ranked_recommendations()
        return [item["movie"] for item in ranked]

    def get_content_based_recommendations(self) -> List[Movie]:
        """Backward-compatible content-based recommendations list."""
        current_movie_ids = self._get_user_movie_history()

        if not current_movie_ids:
            qs = self._get_hidden_filter(Movie.objects.all())
            return list(qs.order_by("-created_date")[: self.limit])

        user_tags = Tag.objects.filter(movie__id__in=current_movie_ids).distinct()
        user_genres = Genre.objects.filter(movie__id__in=current_movie_ids).distinct()

        user_tag_ids = list(user_tags.values_list("id", flat=True))
        user_genre_ids = list(user_genres.values_list("id", flat=True))

        qs = (
            Movie.objects.filter(Q(tag__in=user_tag_ids) | Q(genre__in=user_genre_ids))
            .exclude(id__in=current_movie_ids)
            .distinct()
        )

        qs = self._get_hidden_filter(qs)
        qs = qs.annotate(
            tag_matches=Count("tag", filter=Q(tag__in=user_tag_ids), distinct=True),
            genre_matches=Count(
                "genre", filter=Q(genre__in=user_genre_ids), distinct=True
            ),
            total_matches=F("tag_matches") + F("genre_matches"),
        ).order_by("-total_matches", "-views", "-created_date")

        return list(qs[: self.limit])

    def get_similar_movies(self, movie_hash: str) -> List[Movie]:
        """
        Find movies similar to a specific movie.

        Algorithm:
        1. Full-text search by title/subtitle/description
        2. Filter by matching genres/tags
        3. Score by text similarity + metadata matches
        """
        try:
            base_movie = self._get_hidden_filter(Movie.objects.all()).get(hash=movie_hash)
        except Movie.DoesNotExist:
            return []

        base_tags = base_movie.tag.all()
        base_genres = base_movie.genre.all()

        vector = (
            SearchVector("title", weight="A")
            + SearchVector("tagline", weight="B")
            + SearchVector("description", weight="C")
            + SearchVector("keywords", weight="D")
        )
        query = SearchQuery(base_movie.title)

        qs = Movie.objects.exclude(id=base_movie.id).annotate(
            rank=SearchRank(vector, query),
            common_tags=Count("tag", filter=Q(tag__in=base_tags), distinct=True),
            common_genres=Count(
                "genre", filter=Q(genre__in=base_genres), distinct=True
            ),
        )

        qs = qs.annotate(total_common=F("common_tags") + F("common_genres")).filter(
            Q(total_common__gt=0) | Q(rank__gte=0.1)
        )

        qs = qs.distinct()

        qs = self._get_hidden_filter(qs)
        qs = qs.order_by("-total_common", "-common_genres", "-common_tags", "-rank", "-views")

        return list(qs[: self.limit])

    def _get_personalized_ranked(self, exclude_ids: Optional[Set[int]] = None):
        """Internal ranked list with reasons for personalized recommendations."""
        now = timezone.now()
        current_movie_ids = self._get_user_movie_history()
        signal_profile = self._get_signal_profile()
        has_signals = signal_profile["has_signals"]

        if exclude_ids is None:
            exclude_ids = set()

        # Cold start: blend freshness + popularity
        # (users with interaction signals go through the full ranking path)
        if not current_movie_ids and not has_signals:
            base_qs = self._get_hidden_filter(Movie.objects.all()).exclude(id__in=exclude_ids)
            candidates = list(base_qs.order_by("-created_date")[:250])
            pop_max = max([m.views or 0 for m in candidates], default=1)

            scored = []
            for movie in candidates:
                age_days = max((now - movie.created_date).total_seconds() / 86400, 0)
                fresh = 1 / (1 + age_days / 7)
                popular = math.log1p(movie.views or 0) / max(math.log1p(pop_max), 1)
                score = 0.65 * fresh + 0.35 * popular
                reason = "Newly added" if fresh >= popular else "Trending now"
                reason_tag = "new_for_you" if fresh >= popular else "trending_now"
                scored.append(
                    {
                        "movie": movie,
                        "score": score,
                        "reason": reason,
                        "reason_tag": reason_tag,
                    }
                )

            scored.sort(key=lambda x: x["score"], reverse=True)
            selected = scored[: self.limit]
            prefetch_related_objects([item["movie"] for item in selected], "genre", "tag")
            return selected

        # Similar users from movie history
        similar_user_ids_progress = (
            Progress.objects.filter(movie__id__in=current_movie_ids)
            .exclude(user=self.user)
            .values_list("user_id", flat=True)
        )
        similar_user_ids_watchlist = (
            WatchList.objects.filter(movie__id__in=current_movie_ids)
            .exclude(user=self.user)
            .values_list("user_id", flat=True)
        )
        similar_user_ids = set(
            list(similar_user_ids_progress) + list(similar_user_ids_watchlist)
        )

        genre_ids, tag_ids, _, _ = self._get_preference_ids(current_movie_ids)

        base_qs = self._get_hidden_filter(Movie.objects.all()).exclude(
            id__in=current_movie_ids.union(exclude_ids)
        )

        collab_scores: Dict[int, float] = {}
        if similar_user_ids:
            collab_rows = (
                base_qs.filter(
                    Q(progress__user__id__in=similar_user_ids)
                    | Q(watchlist__user__id__in=similar_user_ids)
                )
                .values("id")
                .annotate(
                    score=Count(
                        "progress",
                        filter=Q(progress__user__id__in=similar_user_ids),
                        distinct=True,
                    )
                    + Count(
                        "watchlist",
                        filter=Q(watchlist__user__id__in=similar_user_ids),
                        distinct=True,
                    )
                )
                .order_by("-score")[:300]
            )
            collab_scores = {row["id"]: float(row["score"] or 0) for row in collab_rows}

        content_scores: Dict[int, float] = {}
        if genre_ids or tag_ids:
            # NOTE: annotations are built only for non-empty id lists because
            # Django compiles Count(filter=Q(field__in=[])) to a constant 0,
            # which collapses the F()-based score sum to literal 0 (e.g. a
            # history without tags would zero the whole content term).
            match_annotations = {}
            content_filter = Q()
            if genre_ids:
                match_annotations["genre_matches"] = Count(
                    "genre", filter=Q(genre__id__in=genre_ids), distinct=True
                )
                content_filter |= Q(genre__id__in=genre_ids)
            if tag_ids:
                match_annotations["tag_matches"] = Count(
                    "tag", filter=Q(tag__id__in=tag_ids), distinct=True
                )
                content_filter |= Q(tag__id__in=tag_ids)

            score_expr = None
            for name in match_annotations:
                score_expr = F(name) if score_expr is None else score_expr + F(name)

            content_rows = (
                base_qs.filter(content_filter)
                .values("id")
                .annotate(**match_annotations, score=score_expr)
                .order_by("-score", "-views")[:400]
            )
            content_scores = {
                row["id"]: float(row["score"] or 0) for row in content_rows if row["score"]
            }

        recent_rows = list(base_qs.order_by("-created_date").values("id", "created_date")[:500])
        fresh_scores: Dict[int, float] = {}
        for row in recent_rows:
            age_days = max((now - row["created_date"]).total_seconds() / 86400, 0)
            fresh_scores[row["id"]] = 1 / (1 + age_days / 10)

        popular_rows = list(base_qs.order_by("-views").values("id", "views")[:500])
        pop_raw = {
            row["id"]: math.log1p(row["views"] or 0)
            for row in popular_rows
            if row.get("id")
        }

        collab_norm = self._normalize(collab_scores)
        content_norm = self._normalize(content_scores)
        fresh_norm = self._normalize(fresh_scores)
        popular_norm = self._normalize(pop_raw)

        candidate_ids = set()
        candidate_ids.update(collab_norm.keys())
        candidate_ids.update(content_norm.keys())
        candidate_ids.update(fresh_norm.keys())
        candidate_ids.update(popular_norm.keys())

        # Signal affinity: expand the candidate pool with movies matching
        # positively-signaled genres/tags, then score all candidates.
        if has_signals:
            positive_genres = [
                genre_id
                for genre_id, value in signal_profile["genre_affinity"].items()
                if value > 0
            ]
            positive_tags = [
                tag_id
                for tag_id, value in signal_profile["tag_affinity"].items()
                if value > 0
            ]
            if positive_genres or positive_tags:
                signal_pool = (
                    base_qs.filter(
                        Q(genre__id__in=positive_genres) | Q(tag__id__in=positive_tags)
                    )
                    .values_list("id", flat=True)
                    .distinct()[:300]
                )
                candidate_ids.update(signal_pool)

        signal_scores = self._get_signal_scores(candidate_ids)
        weights = self._renormalized_weights(
            self.RANKED_WEIGHTS, drop=None if has_signals else "signal"
        )

        if not candidate_ids:
            fallback = list(base_qs.order_by("-created_date")[: self.limit])
            return [
                {
                    "movie": movie,
                    "score": 1.0,
                    "reason": "Newly added",
                    "reason_tag": "new_for_you",
                }
                for movie in fallback
            ]

        movies = (
            Movie.objects.filter(id__in=candidate_ids)
            .prefetch_related("genre", "tag")
            .only(
                "id",
                "hash",
                "title",
                "cover",
                "backdrop",
                "description",
                "duration",
                "date",
                "created_date",
                "views",
                "tmdb_rating",
                "tmdb_votes",
                "tagline",
            )
        )
        movie_map = {movie.id: movie for movie in movies}

        scored = []
        for movie_id in candidate_ids:
            movie = movie_map.get(movie_id)
            if not movie:
                continue

            c_collab = collab_norm.get(movie_id, 0.0)
            c_content = content_norm.get(movie_id, 0.0)
            c_fresh = fresh_norm.get(movie_id, 0.0)
            c_popular = popular_norm.get(movie_id, 0.0)
            c_signal = signal_scores.get(movie_id, 0.0)

            score = (
                weights["collab"] * c_collab
                + weights["content"] * c_content
                + weights.get("signal", 0.0) * c_signal
                + weights["fresh"] * c_fresh
                + weights["popular"] * c_popular
            )

            if (
                has_signals
                and c_signal > 0
                and c_signal >= max(c_collab, c_content, c_fresh, c_popular)
            ):
                reason = "Because you liked similar titles"
                reason_tag = "because_you_liked"
            elif c_collab >= max(c_content, c_fresh, c_popular) and c_collab > 0:
                reason = "Because similar viewers liked it"
                reason_tag = "similar_taste"
            elif c_content >= max(c_fresh, c_popular) and c_content > 0:
                reason = "Matches your favorite genres"
                reason_tag = "because_you_watched"
            elif c_fresh >= c_popular:
                reason = "Newly added"
                reason_tag = "new_for_you"
            else:
                reason = "Trending now"
                reason_tag = "trending_now"

            scored.append(
                {
                    "movie": movie,
                    "score": score,
                    "reason": reason,
                    "reason_tag": reason_tag,
                }
            )

        scored.sort(key=lambda x: x["score"], reverse=True)

        # Diversity-aware pass (avoid repetitive top genre concentration)
        diversified = []
        genre_usage = Counter()

        for item in scored:
            if len(diversified) >= self.limit:
                break

            movie = item["movie"]
            movie_genres = list(movie.genre.all()[:2])
            primary_genre_id = movie_genres[0].id if movie_genres else None

            if primary_genre_id and genre_usage[primary_genre_id] >= 2:
                continue

            diversified.append(item)
            if primary_genre_id:
                genre_usage[primary_genre_id] += 1

        if len(diversified) < self.limit:
            existing_ids = {item["movie"].id for item in diversified}
            for item in scored:
                if len(diversified) >= self.limit:
                    break
                if item["movie"].id in existing_ids:
                    continue
                diversified.append(item)

        return diversified[: self.limit]

    def get_ranked_recommendations(self, movie_hash: str = None):
        """
        Public method returning recommendations with reasons.

        Returns:
            List[Dict]:
            [{"movie": Movie, "score": float, "reason": str, "reason_tag": str}, ...]
        """
        if movie_hash:
            similar = self.get_similar_movies(movie_hash)
            ranked = [
                {
                    "movie": movie,
                    "score": 1.0,
                    "reason": "Because it's similar to what you're watching",
                    "reason_tag": "similar_now",
                }
                for movie in similar[: self.limit]
            ]

            if len(ranked) < self.limit:
                exclude_ids = {item["movie"].id for item in ranked}
                fallback = self._get_personalized_ranked(exclude_ids=exclude_ids)
                ranked.extend(fallback[: self.limit - len(ranked)])

            return ranked[: self.limit]

        return self._get_personalized_ranked()

    def get_dynamic_recently_added(self, limit: int = 10):
        """
        Dynamic "recent" rail:
        freshness + taste match + popularity (not purely fixed order).
        """
        now = timezone.now()
        signal_profile = self._get_signal_profile()
        has_signals = signal_profile["has_signals"]

        recent_candidates = list(
            self._get_hidden_filter(Movie.objects.all())
            .prefetch_related("genre", "tag")
            .order_by("-created_date")[:300]
        )

        if not recent_candidates:
            return []

        current_movie_ids = self._get_user_movie_history()
        if not current_movie_ids and not has_signals:
            return [
                {
                    "movie": movie,
                    "score": 1.0,
                    "reason": "Newly added",
                    "reason_tag": "new_for_you",
                }
                for movie in recent_candidates[:limit]
            ]

        genre_ids, _, _, _ = self._get_preference_ids(current_movie_ids)
        preference_genres = set(genre_ids)

        signal_scores = self._get_signal_scores(
            {movie.id for movie in recent_candidates}
        )
        weights = self._renormalized_weights(
            self.RECENT_WEIGHTS, drop=None if has_signals else "signal"
        )

        pop_max = max([math.log1p(movie.views or 0) for movie in recent_candidates], default=1)

        scored = []
        for movie in recent_candidates:
            age_days = max((now - movie.created_date).total_seconds() / 86400, 0)
            fresh = 1 / (1 + age_days / 7)

            movie_genre_ids = {genre.id for genre in movie.genre.all()}
            if movie_genre_ids and preference_genres:
                overlap = len(movie_genre_ids.intersection(preference_genres)) / len(
                    movie_genre_ids
                )
            else:
                overlap = 0.0

            popularity = math.log1p(movie.views or 0) / max(pop_max, 1)
            signal_score = signal_scores.get(movie.id, 0.0)
            score = (
                weights["fresh"] * fresh
                + weights["overlap"] * overlap
                + weights.get("signal", 0.0) * signal_score
                + weights["popular"] * popularity
            )

            if overlap >= 0.34:
                reason = "New and aligned with your taste"
                reason_tag = "new_and_relevant"
            elif popularity > fresh:
                reason = "Recently popular"
                reason_tag = "recent_trending"
            else:
                reason = "Newly added"
                reason_tag = "new_for_you"

            scored.append(
                {
                    "movie": movie,
                    "score": score,
                    "reason": reason,
                    "reason_tag": reason_tag,
                }
            )

        # "Recently added" must remain truthful. Personalization may choose
        # the second half of the rail, but can never bury fresh imports behind
        # an old high-affinity title (the previous behavior kept months-old
        # movies at position zero).
        freshness_quota = min(len(scored), max(1, (limit + 1) // 2))
        freshest = scored[:freshness_quota]
        fresh_ids = {item["movie"].id for item in freshest}
        personalized_tail = sorted(
            (item for item in scored if item["movie"].id not in fresh_ids),
            key=lambda item: item["score"],
            reverse=True,
        )
        return (freshest + personalized_tail)[:limit]

    def get_recommendations(self, movie_hash: str = None) -> List[Movie]:
        """Backward-compatible movie list response."""
        ranked = self.get_ranked_recommendations(movie_hash=movie_hash)
        return [item["movie"] for item in ranked]
