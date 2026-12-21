import hashlib
import json
import logging
import os
import re
import select
import subprocess
import sys
import threading
import time
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from celery import shared_task
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from shared.helper import Helper

from core.models import (
    AISubtitleTrack,
    Episode,
    Genre,
    Media,
    Movie,
    Season,
    Tag,
)
from core.subtitle_ai import (
    build_track_payload_from_existing_subtitle,
    resolve_ai_subtitle_target,
    resolve_subtitle_for_language,
    resolve_target_duration,
    resolve_target_media_url,
    validate_subtitle_language,
)

logger = logging.getLogger(__name__)
helper = Helper()


class TMDBEnricher:
    """Handles all TMDB API interactions and movie enrichment"""

    def __init__(self):
        self.api_key = os.getenv("TMDB_API_KEY")
        self.api_url = "https://api.themoviedb.org/3"
        self.img_url = "https://image.tmdb.org/t/p"

    def search_movie(self, title: str, year: Optional[int] = None) -> Optional[Dict]:
        """Search for a movie on TMDB"""
        try:
            params = {
                "api_key": self.api_key,
                "query": title,
                "language": "en-US",
            }

            if year:
                params["year"] = str(year)

            response = requests.get(
                f"{self.api_url}/search/movie", params=params, timeout=10
            )
            response.raise_for_status()
            data = response.json()

            if data.get("results"):
                # Return the best match (first result is usually most relevant)
                return data["results"][0]

            return None

        except Exception as e:
            logger.error(f"Error searching movie '{title}': {str(e)}")
            return None

    def get_movie_details(self, tmdb_id: int) -> Optional[Dict]:
        """Get detailed movie information from TMDB"""
        try:
            response = requests.get(
                f"{self.api_url}/movie/{tmdb_id}",
                params={
                    "api_key": self.api_key,
                    "language": "en-US",
                    "append_to_response": "credits,keywords,videos,images",
                },
                timeout=10,
            )
            response.raise_for_status()
            return response.json()

        except Exception as e:
            logger.error(f"Error getting movie details for ID {tmdb_id}: {str(e)}")
            return None

    def download_image(self, image_path: str, size: str = "w780") -> Optional[BytesIO]:
        """Download image from TMDB"""
        if not image_path:
            return None

        try:
            url = f"{self.img_url}/{size}{image_path}"
            response = requests.get(url, timeout=10, stream=True)
            response.raise_for_status()

            return BytesIO(response.content)

        except Exception as e:
            logger.error(f"Error downloading image {image_path}: {str(e)}")
            return None


@shared_task(bind=True, max_retries=3)
def enrich_movies_metadata(self):
    """
    Celery task to enrich movies with TMDB metadata.
    Runs continuously, processing one movie at a time with 60-second intervals.
    """
    try:
        # Find movies that need metadata enrichment
        # Order by newest first (created_date DESC)
        movies_to_process = Movie.objects.filter(
            metadata=False, hidden=False, bypass_metadata=False
        ).order_by("-created_date")

        if not movies_to_process.exists():
            logger.info(
                "No movies to process. All movies have metadata or are bypassed."
            )
            return {
                "status": "success",
                "message": "No movies to process",
                "processed": 0,
            }

        # Get the first movie to process
        movie = movies_to_process.first()

        logger.info(f"Processing movie: {movie.title} ({movie.date})")

        # Process the movie
        result = enrich_single_movie(movie.id)

        logger.info(f"Movie processed: {movie.title} - Result: {result['status']}")

        return result

    except Exception as e:
        logger.error(f"Error in enrich_movies_metadata task: {str(e)}", exc_info=True)
        raise self.retry(exc=e, countdown=60)


def enrich_single_movie(movie_id: int) -> Dict[str, Any]:
    """
    Enrich a single movie with TMDB metadata.
    Returns a dict with status and details.
    """
    enricher = TMDBEnricher()

    try:
        movie = Movie.objects.get(id=movie_id)
    except Movie.DoesNotExist:
        return {"status": "error", "message": "Movie not found"}

    # Extract year from date if available
    year = movie.date.year if movie.date else None

    # Search for the movie on TMDB
    search_result = enricher.search_movie(movie.title, year)

    if not search_result:
        logger.warning(f"Movie not found on TMDB: {movie.title}")
        movie.bypass_metadata = True
        movie.save()

        # Sleep to respect TMDB API rate limits
        time.sleep(2)

        return {
            "status": "skipped",
            "message": "Movie not found on TMDB",
            "movie": movie.title,
        }

    # Get detailed information
    tmdb_id = search_result["id"]
    details = enricher.get_movie_details(tmdb_id)

    if not details:
        logger.warning(f"Could not get details for movie: {movie.title}")
        movie.bypass_metadata = True
        movie.save()

        # Sleep to respect TMDB API rate limits
        time.sleep(2)

        return {
            "status": "error",
            "message": "Could not get movie details",
            "movie": movie.title,
        }

    # Start a transaction to ensure all updates happen together
    with transaction.atomic():
        # Update basic information
        if not movie.description and details.get("overview"):
            movie.description = details["overview"]

        if not movie.date and details.get("release_date"):
            movie.date = details["release_date"]

        # Update title to match TMDB (original title)
        if details.get("original_title"):
            movie.title = details["original_title"]

        # Add new metadata fields
        if details.get("tagline"):
            movie.tagline = details["tagline"]

        if details.get("runtime"):
            # Runtime is in minutes, we store in seconds
            if movie.duration == 0:  # Only update if not set
                movie.duration = details["runtime"] * 60

        if details.get("vote_average"):
            movie.tmdb_rating = details["vote_average"]

        if details.get("vote_count"):
            movie.tmdb_votes = details["vote_count"]

        if details.get("popularity"):
            movie.tmdb_popularity = details["popularity"]

        if details.get("original_language"):
            movie.original_language = details["original_language"]

        if details.get("budget"):
            movie.budget = details["budget"]

        if details.get("revenue"):
            movie.revenue = details["revenue"]

        # Process genres (TMDB provides genre IDs and names)
        if details.get("genres"):
            for genre_data in details["genres"]:
                genre, created = Genre.objects.get_or_create(
                    name=genre_data["name"], defaults={"tmdb_id": genre_data["id"]}
                )
                movie.genre.add(genre)
                if created:
                    logger.info(f"Created genre: {genre.name}")

        # Process cast (limit to 6 as requested)
        if details.get("credits", {}).get("cast"):
            cast_list = details["credits"]["cast"][:6]

            for cast_member in cast_list:
                tag, created = Tag.objects.get_or_create(
                    name=cast_member["name"],
                    defaults={"tmdb_id": cast_member.get("id")},
                )

                # Download and save actor profile image if not exists
                if not tag.cover and cast_member.get("profile_path"):
                    try:
                        image_data = enricher.download_image(
                            cast_member["profile_path"], "w500"
                        )
                        if image_data:
                            # Generate UUID filename: [UUID].jpg
                            import uuid

                            filename = f"{uuid.uuid4()}.jpg"

                            # Save to temp file
                            temp_path = f"/tmp/{filename}"
                            with open(temp_path, "wb") as f:
                                f.write(image_data.getvalue())

                            # Resize image
                            resized_path = helper.resize_image(temp_path, 500, crop=500)

                            # Upload to S3 and get filename back
                            uploaded_filename = helper.upload_file(resized_path)

                            # Update tag cover with just the filename
                            if uploaded_filename:
                                Tag.objects.filter(id=tag.id).update(
                                    cover=uploaded_filename
                                )
                                tag.refresh_from_db()

                            # Cleanup temp files
                            if os.path.exists(temp_path):
                                os.remove(temp_path)
                            if os.path.exists(resized_path):
                                os.remove(resized_path)

                            logger.info(f"Downloaded cover for cast: {tag.name}")
                    except Exception as e:
                        logger.error(
                            f"Error downloading cover for {tag.name}: {str(e)}"
                        )

                movie.tag.add(tag)
                if created:
                    logger.info(f"Created tag: {tag.name}")

        # Process keywords for better search/recommendations
        if details.get("keywords", {}).get("keywords"):
            keywords = [kw["name"] for kw in details["keywords"]["keywords"][:10]]
            movie.keywords = ", ".join(keywords)

        # Download and save movie poster (vertical image for grid/list views)
        if details.get("poster_path"):
            try:
                image_data = enricher.download_image(details["poster_path"], "w780")
                if image_data:
                    # Generate UUID filename: [UUID].jpg
                    import uuid

                    filename = f"{uuid.uuid4()}.jpg"

                    # Save to temp file
                    temp_path = f"/tmp/{filename}"
                    with open(temp_path, "wb") as f:
                        f.write(image_data.getvalue())

                    # Resize poster (keep vertical aspect ratio)
                    resized_path = helper.resize_image(temp_path, 780)

                    # Upload to S3 and get filename back
                    uploaded_filename = helper.upload_file(resized_path)

                    # Store filename in temporary attribute (will be used in update below)
                    if uploaded_filename:
                        movie._cover_s3_path = uploaded_filename

                    # Cleanup temp files
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                    if os.path.exists(resized_path):
                        os.remove(resized_path)

                    logger.info(f"Downloaded poster for movie: {movie.title}")
            except Exception as e:
                logger.error(f"Error downloading poster for {movie.title}: {str(e)}")

        # Download and save movie backdrop (horizontal promotional image)
        if details.get("backdrop_path"):
            try:
                image_data = enricher.download_image(details["backdrop_path"], "w1280")
                if image_data:
                    # Generate UUID filename: [UUID].jpg
                    import uuid

                    filename = f"{uuid.uuid4()}.jpg"

                    # Save to temp file
                    temp_path = f"/tmp/{filename}"
                    with open(temp_path, "wb") as f:
                        f.write(image_data.getvalue())

                    # Resize backdrop (keep horizontal aspect ratio)
                    resized_path = helper.resize_image(temp_path, 1280)

                    # Upload to S3 and get filename back
                    uploaded_filename = helper.upload_file(resized_path)

                    # Store filename in temporary attribute (will be used in update below)
                    if uploaded_filename:
                        movie._backdrop_s3_path = uploaded_filename

                    # Cleanup temp files
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                    if os.path.exists(resized_path):
                        os.remove(resized_path)

                    logger.info(
                        f"Downloaded and uploaded cover for movie: {movie.title}"
                    )
            except Exception as e:
                logger.error(
                    f"Error downloading cover for movie {movie.title}: {str(e)}"
                )

    # Prepare update data
    update_data = {
        "title": movie.title,
        "description": movie.description,
        "date": movie.date,
        "tagline": movie.tagline,
        "duration": movie.duration,
        "tmdb_rating": movie.tmdb_rating,
        "tmdb_votes": movie.tmdb_votes,
        "tmdb_popularity": movie.tmdb_popularity,
        "original_language": movie.original_language,
        "budget": movie.budget,
        "revenue": movie.revenue,
        "keywords": movie.keywords,
        "metadata": True,
    }

    # Add cover (poster) if it was set
    if hasattr(movie, "_cover_s3_path"):
        update_data["cover"] = movie._cover_s3_path

    # Add backdrop if it was set
    if hasattr(movie, "_backdrop_s3_path"):
        update_data["backdrop"] = movie._backdrop_s3_path

    # Mark as enriched and save all changes at once without triggering signals
    Movie.objects.filter(id=movie.id).update(**update_data)

    logger.info(f"Successfully enriched movie: {movie.title}")

    # Sleep to respect TMDB API rate limits (40 requests per 10 seconds)
    # Adding 2 seconds delay between operations to be safe
    time.sleep(2)

    return {
        "status": "success",
        "message": "Movie enriched successfully",
        "movie": movie.title,
        "tmdb_id": tmdb_id,
    }


class TMDBSeriesEnricher:
    """Handles all TMDB API interactions for TV series enrichment"""

    def __init__(self):
        self.api_key = os.getenv("TMDB_API_KEY")
        self.api_url = "https://api.themoviedb.org/3"
        self.img_url = "https://image.tmdb.org/t/p"

    def search_tv_series(self, name: str, year: Optional[int] = None) -> Optional[Dict]:
        """Search for a TV series on TMDB"""
        try:
            params = {
                "api_key": self.api_key,
                "query": name,
                "language": "en-US",
            }

            if year:
                params["first_air_date_year"] = str(year)

            response = requests.get(
                f"{self.api_url}/search/tv", params=params, timeout=10
            )
            response.raise_for_status()
            data = response.json()

            if data.get("results"):
                return data["results"][0]

            return None

        except Exception as e:
            logger.error(f"Error searching TV series '{name}': {str(e)}")
            return None

    def get_tv_details(self, tmdb_id: int) -> Optional[Dict]:
        """Get detailed TV series information from TMDB"""
        try:
            response = requests.get(
                f"{self.api_url}/tv/{tmdb_id}",
                params={
                    "api_key": self.api_key,
                    "language": "en-US",
                    "append_to_response": "credits,keywords,images",
                },
                timeout=10,
            )
            response.raise_for_status()
            return response.json()

        except Exception as e:
            logger.error(f"Error getting TV details for ID {tmdb_id}: {str(e)}")
            return None

    def get_season_details(self, tmdb_id: int, season_number: int) -> Optional[Dict]:
        """Get detailed season information from TMDB"""
        try:
            response = requests.get(
                f"{self.api_url}/tv/{tmdb_id}/season/{season_number}",
                params={
                    "api_key": self.api_key,
                    "language": "en-US",
                },
                timeout=10,
            )
            response.raise_for_status()
            return response.json()

        except Exception as e:
            logger.error(
                f"Error getting season {season_number} details for TV ID {tmdb_id}: {str(e)}"
            )
            return None

    def download_image(self, image_path: str, size: str = "w780") -> Optional[BytesIO]:
        """Download image from TMDB"""
        if not image_path:
            return None

        try:
            url = f"{self.img_url}/{size}{image_path}"
            response = requests.get(url, timeout=10, stream=True)
            response.raise_for_status()

            return BytesIO(response.content)

        except Exception as e:
            logger.error(f"Error downloading image {image_path}: {str(e)}")
            return None


@shared_task(bind=True, max_retries=3)
def enrich_series_metadata(self):
    """
    Celery task to enrich TV series (Media) with TMDB metadata.
    Processes one series at a time with 10-second intervals.
    Only enriches if 100% confident about the match.
    """
    try:
        # Find Media (series) that need metadata enrichment
        series_to_process = Media.objects.filter(
            metadata=False, hidden=False, bypass_metadata=False
        ).order_by("-created_date")

        if not series_to_process.exists():
            logger.info("No series to process. All have metadata or are bypassed.")
            return {
                "status": "success",
                "message": "No series to process",
                "processed": 0,
            }

        # Get the first series to process
        series = series_to_process.first()

        logger.info(f"Processing series: {series.name}")

        # Process the series
        result = enrich_single_series(series.id)

        logger.info(f"Series processed: {series.name} - Result: {result['status']}")

        return result

    except Exception as e:
        logger.error(f"Error in enrich_series_metadata task: {str(e)}", exc_info=True)
        raise self.retry(exc=e, countdown=60)


def enrich_single_series(media_id: int) -> Dict[str, Any]:
    """
    Enrich a single TV series (Media) with TMDB metadata.
    Only enriches if 100% confident about the match (exact seasons and episodes).
    """
    enricher = TMDBSeriesEnricher()

    try:
        series = Media.objects.get(id=media_id)
    except Media.DoesNotExist:
        return {"status": "error", "message": "Series not found"}

    # Extract year from date if available
    year = series.date.year if series.date else None

    # Search for the TV series on TMDB
    search_result = enricher.search_tv_series(series.name, year)

    if not search_result:
        logger.warning(f"TV series not found on TMDB: {series.name}")
        series.bypass_metadata = True
        series.save()
        time.sleep(2)
        return {
            "status": "skipped",
            "message": "TV series not found on TMDB",
            "series": series.name,
        }

    # Get detailed information
    tmdb_id = search_result["id"]

    # Check if another Media already has this TMDB ID
    existing_media_with_tmdb = (
        Media.objects.filter(tmdb_id=tmdb_id).exclude(id=series.id).first()
    )
    if existing_media_with_tmdb:
        logger.warning(
            f"TMDB ID {tmdb_id} already assigned to another series: {existing_media_with_tmdb.name} (ID: {existing_media_with_tmdb.id})"
        )
        series.bypass_metadata = True
        series.save()
        time.sleep(2)
        return {
            "status": "skipped",
            "message": f"TMDB ID {tmdb_id} already exists for series: {existing_media_with_tmdb.name}",
            "series": series.name,
            "duplicate_series": existing_media_with_tmdb.name,
        }

    details = enricher.get_tv_details(tmdb_id)

    if not details:
        logger.warning(f"Could not get details for series: {series.name}")
        series.bypass_metadata = True
        series.save()
        time.sleep(2)
        return {
            "status": "error",
            "message": "Could not get series details",
            "series": series.name,
        }

    # VALIDATION: Check if local seasons are a subset of TMDB seasons
    existing_seasons = Season.objects.filter(media=series, hidden=False).order_by(
        "number"
    )
    existing_season_numbers = set(existing_seasons.values_list("number", flat=True))

    # Get TMDB seasons (excluding season 0 which is usually specials)
    tmdb_seasons = [s for s in details.get("seasons", []) if s["season_number"] > 0]
    tmdb_season_numbers = {s["season_number"] for s in tmdb_seasons}

    # Check if local seasons are a subset (or equal) to TMDB seasons
    # This allows us to have fewer seasons locally than on TMDB
    if not existing_season_numbers.issubset(tmdb_season_numbers):
        logger.warning(
            f"Season mismatch for {series.name}: Local={existing_season_numbers}, TMDB={tmdb_season_numbers}"
        )
        series.bypass_metadata = True
        series.save()
        time.sleep(2)
        return {
            "status": "skipped",
            "message": "Local seasons not found in TMDB (possible mismatch)",
            "series": series.name,
            "local_seasons": list(existing_season_numbers),
            "tmdb_seasons": list(tmdb_season_numbers),
        }

    # VALIDATION: Check episode counts for each season
    for season in existing_seasons:
        existing_episode_count = Episode.objects.filter(
            season=season, hidden=False
        ).count()

        # Find matching TMDB season
        tmdb_season_data = next(
            (s for s in tmdb_seasons if s["season_number"] == season.number), None
        )

        if not tmdb_season_data:
            logger.warning(
                f"Season {season.number} not found in TMDB for {series.name}"
            )
            series.bypass_metadata = True
            series.save()
            time.sleep(2)
            return {
                "status": "skipped",
                "message": f"Season {season.number} not found in TMDB",
                "series": series.name,
            }

        tmdb_episode_count = tmdb_season_data.get("episode_count", 0)

        # If episode count doesn't match, check if local episodes exist in TMDB by number/title
        if existing_episode_count != tmdb_episode_count:
            logger.info(
                f"Episode count mismatch for {series.name} S{season.number}: "
                f"Local={existing_episode_count}, TMDB={tmdb_episode_count}. "
                f"Checking individual episodes..."
            )

            # Get detailed season info with episode list
            season_details = enricher.get_season_details(tmdb_id, season.number)

            if not season_details or not season_details.get("episodes"):
                logger.warning(f"Could not get season details for S{season.number}")
                series.bypass_metadata = True
                series.save()
                time.sleep(2)
                return {
                    "status": "skipped",
                    "message": f"Could not get season {season.number} details",
                    "series": series.name,
                }

            # Get local episodes
            local_episodes = Episode.objects.filter(season=season, hidden=False)
            tmdb_episodes = season_details["episodes"]

            # Create a dict of TMDB episodes by episode number
            tmdb_ep_by_number = {ep["episode_number"]: ep for ep in tmdb_episodes}

            # Check if all local episodes exist in TMDB
            all_episodes_match = True
            for local_ep in local_episodes:
                if local_ep.number not in tmdb_ep_by_number:
                    logger.warning(
                        f"Local episode S{season.number}E{local_ep.number} not found in TMDB"
                    )
                    all_episodes_match = False
                    break

                # Optional: check title similarity if both exist
                tmdb_ep = tmdb_ep_by_number[local_ep.number]
                if local_ep.title and tmdb_ep.get("name"):
                    # Simple title check - if titles are very different, log a warning
                    local_title_lower = local_ep.title.lower()
                    tmdb_title_lower = tmdb_ep["name"].lower()

                    # Check if titles are similar (at least 30% overlap or one contains the other)
                    if (
                        local_title_lower not in tmdb_title_lower
                        and tmdb_title_lower not in local_title_lower
                    ):
                        logger.info(
                            f"Title mismatch for S{season.number}E{local_ep.number}: "
                            f"Local='{local_ep.title}' vs TMDB='{tmdb_ep['name']}' "
                            f"(proceeding anyway as episode number matches)"
                        )

            if not all_episodes_match:
                logger.warning(
                    f"Not all local episodes found in TMDB for {series.name} S{season.number}"
                )
                series.bypass_metadata = True
                series.save()
                time.sleep(2)
                return {
                    "status": "skipped",
                    "message": f"Local episodes not found in TMDB for season {season.number}",
                    "series": series.name,
                    "season": season.number,
                }

            logger.info(
                f"✅ All local episodes found in TMDB for S{season.number} "
                f"(different total count is OK)"
            )

    # 100% MATCH CONFIRMED - Proceed with enrichment
    logger.info(
        f"✅ 100% match confirmed for {series.name} - proceeding with enrichment"
    )

    with transaction.atomic():
        # Update series (Media) information
        if not series.description and details.get("overview"):
            series.description = details["overview"]

        if details.get("first_air_date"):
            series.first_air_date = details["first_air_date"]

        if details.get("last_air_date"):
            series.last_air_date = details["last_air_date"]

        if details.get("original_name"):
            series.name = details["original_name"]

        if details.get("tagline"):
            series.tagline = details["tagline"]

        if details.get("vote_average"):
            series.tmdb_rating = details["vote_average"]

        if details.get("vote_count"):
            series.tmdb_votes = details["vote_count"]

        if details.get("popularity"):
            series.tmdb_popularity = details["popularity"]

        if details.get("original_language"):
            series.original_language = details["original_language"]

        if details.get("number_of_seasons"):
            series.number_of_seasons = details["number_of_seasons"]

        if details.get("number_of_episodes"):
            series.number_of_episodes = details["number_of_episodes"]

        if details.get("status"):
            series.status = details["status"]

        series.tmdb_id = tmdb_id

        # Process genres
        if details.get("genres"):
            for genre_data in details["genres"]:
                genre, created = Genre.objects.get_or_create(
                    name=genre_data["name"], defaults={"tmdb_id": genre_data["id"]}
                )
                series.genre.add(genre)

        # Process cast (top 6)
        if details.get("credits", {}).get("cast"):
            cast_list = details["credits"]["cast"][:6]

            for cast_member in cast_list:
                tag, created = Tag.objects.get_or_create(
                    name=cast_member["name"],
                    defaults={"tmdb_id": cast_member.get("id")},
                )

                # Download actor profile image if not exists
                if not tag.cover and cast_member.get("profile_path"):
                    try:
                        image_data = enricher.download_image(
                            cast_member["profile_path"], "w500"
                        )
                        if image_data:
                            import uuid

                            filename = f"{uuid.uuid4()}.jpg"
                            temp_path = f"/tmp/{filename}"

                            with open(temp_path, "wb") as f:
                                f.write(image_data.getvalue())

                            resized_path = helper.resize_image(temp_path, 500, crop=500)
                            uploaded_filename = helper.upload_file(resized_path)

                            if uploaded_filename:
                                Tag.objects.filter(id=tag.id).update(
                                    cover=uploaded_filename
                                )
                                tag.refresh_from_db()

                            if os.path.exists(temp_path):
                                os.remove(temp_path)
                            if os.path.exists(resized_path):
                                os.remove(resized_path)

                            logger.info(f"Downloaded cover for cast: {tag.name}")
                    except Exception as e:
                        logger.error(
                            f"Error downloading cover for {tag.name}: {str(e)}"
                        )

                series.tag.add(tag)

        # Download and save series poster
        if details.get("poster_path"):
            try:
                image_data = enricher.download_image(details["poster_path"], "w780")
                if image_data:
                    import uuid

                    filename = f"{uuid.uuid4()}.jpg"
                    temp_path = f"/tmp/{filename}"

                    with open(temp_path, "wb") as f:
                        f.write(image_data.getvalue())

                    resized_path = helper.resize_image(temp_path, 780)
                    uploaded_filename = helper.upload_file(resized_path)

                    if uploaded_filename:
                        series._cover_s3_path = uploaded_filename

                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                    if os.path.exists(resized_path):
                        os.remove(resized_path)

                    logger.info(f"Downloaded poster for series: {series.name}")
            except Exception as e:
                logger.error(f"Error downloading poster for {series.name}: {str(e)}")

        # Download and save series backdrop
        if details.get("backdrop_path"):
            try:
                image_data = enricher.download_image(details["backdrop_path"], "w1280")
                if image_data:
                    import uuid

                    filename = f"{uuid.uuid4()}.jpg"
                    temp_path = f"/tmp/{filename}"

                    with open(temp_path, "wb") as f:
                        f.write(image_data.getvalue())

                    resized_path = helper.resize_image(temp_path, 1280)
                    uploaded_filename = helper.upload_file(resized_path)

                    if uploaded_filename:
                        series._backdrop_s3_path = uploaded_filename

                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                    if os.path.exists(resized_path):
                        os.remove(resized_path)

                    logger.info(f"Downloaded backdrop for series: {series.name}")
            except Exception as e:
                logger.error(f"Error downloading backdrop for {series.name}: {str(e)}")

        # Enrich each season
        for season in existing_seasons:
            season_details = enricher.get_season_details(tmdb_id, season.number)

            if season_details:
                if not season.title and season_details.get("name"):
                    season.title = season_details["name"]

                if not season.description and season_details.get("overview"):
                    season.description = season_details["overview"]

                if season_details.get("air_date"):
                    season.date = season_details["air_date"]

                season.tmdb_id = season_details.get("id")
                season.episode_count = season_details.get("episode_count")

                # Download season poster
                if season_details.get("poster_path"):
                    try:
                        image_data = enricher.download_image(
                            season_details["poster_path"], "w780"
                        )
                        if image_data:
                            import uuid

                            filename = f"{uuid.uuid4()}.jpg"
                            temp_path = f"/tmp/{filename}"

                            with open(temp_path, "wb") as f:
                                f.write(image_data.getvalue())

                            resized_path = helper.resize_image(temp_path, 780)
                            uploaded_filename = helper.upload_file(resized_path)

                            if uploaded_filename:
                                Season.objects.filter(id=season.id).update(
                                    cover=uploaded_filename
                                )

                            if os.path.exists(temp_path):
                                os.remove(temp_path)
                            if os.path.exists(resized_path):
                                os.remove(resized_path)

                            logger.info(f"Downloaded poster for season {season.number}")
                    except Exception as e:
                        logger.error(
                            f"Error downloading season {season.number} poster: {str(e)}"
                        )

                # Update season fields
                Season.objects.filter(id=season.id).update(
                    title=season.title,
                    description=season.description,
                    date=season.date,
                    tmdb_id=season.tmdb_id,
                    episode_count=season.episode_count,
                )

            time.sleep(1)  # Rate limiting

    # Save series with all updates
    update_data = {
        "name": series.name,
        "description": series.description,
        "date": series.date,
        "tagline": series.tagline,
        "tmdb_id": series.tmdb_id,
        "tmdb_rating": series.tmdb_rating,
        "tmdb_votes": series.tmdb_votes,
        "tmdb_popularity": series.tmdb_popularity,
        "original_language": series.original_language,
        "first_air_date": series.first_air_date,
        "last_air_date": series.last_air_date,
        "number_of_seasons": series.number_of_seasons,
        "number_of_episodes": series.number_of_episodes,
        "status": series.status,
        "metadata": True,
    }

    if hasattr(series, "_cover_s3_path"):
        update_data["cover"] = series._cover_s3_path

    if hasattr(series, "_backdrop_s3_path"):
        update_data["backdrop"] = series._backdrop_s3_path

    Media.objects.filter(id=series.id).update(**update_data)

    logger.info(f"Successfully enriched series: {series.name}")

    time.sleep(2)  # Rate limiting

    return {
        "status": "success",
        "message": "Series enriched successfully",
        "series": series.name,
        "tmdb_id": tmdb_id,
        "seasons": len(existing_seasons),
    }


MEDIA_PIPELINE_SUPPORTED_EXTENSIONS = {
    ".mp4",
    ".m4v",
    ".mkv",
    ".avi",
    ".mov",
    ".webm",
    ".m4a",
    ".mp3",
    ".aac",
    ".ogg",
    ".opus",
    ".wav",
    ".flac",
    ".srt",
    ".vtt",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
}
MEDIA_PIPELINE_IGNORE_SUFFIXES = {".part", ".tmp", ".crdownload", ".download"}
MEDIA_PIPELINE_SCAN_LOCK_KEY = "media_pipeline:auto:running_lock"
MEDIA_PIPELINE_TASK_LOCK_KEY = "media_pipeline:auto:task_lock"
MEDIA_PIPELINE_STATE_DIR_ENV = "MEDIA_PIPELINE_SCAN_STATE_DIR"
MEDIA_PIPELINE_STATE_DIR_DEFAULT = "/tmp/nova_media_pipeline_scan"
_LOCAL_CACHE_FALLBACK = {}
_LOCAL_CACHE_FALLBACK_LOCK = threading.Lock()


def _positive_env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(int(os.getenv(name, str(default))), minimum)
    except (TypeError, ValueError):
        return default


MEDIA_PIPELINE_TASK_TIME_LIMIT_SECONDS = _positive_env_int(
    "MEDIA_PIPELINE_TASK_TIME_LIMIT_SECONDS",
    24 * 60 * 60,
    minimum=60 * 60,
)
MEDIA_PIPELINE_TASK_SOFT_TIME_LIMIT_SECONDS = min(
    _positive_env_int(
        "MEDIA_PIPELINE_TASK_SOFT_TIME_LIMIT_SECONDS",
        MEDIA_PIPELINE_TASK_TIME_LIMIT_SECONDS - (5 * 60),
        minimum=30 * 60,
    ),
    MEDIA_PIPELINE_TASK_TIME_LIMIT_SECONDS - 60,
)


def _is_truthy(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _state_cache_key(file_path: str) -> str:
    digest = hashlib.sha1(file_path.encode("utf-8")).hexdigest()
    return f"media_pipeline:auto:file:{digest}"


def _normalize_pipeline_sources(raw_sources) -> list[str]:
    if raw_sources is None:
        return []

    values: list[str] = []
    if isinstance(raw_sources, (list, tuple, set)):
        values = [str(item).strip() for item in raw_sources if str(item).strip()]
    else:
        raw_value = str(raw_sources).strip()
        if not raw_value:
            return []
        # Support comma, semicolon or newline separated lists.
        values = []
        for chunk in raw_value.replace(";", ",").replace("\n", ",").split(","):
            cleaned = chunk.strip()
            if cleaned:
                values.append(cleaned)

    # Deduplicate while preserving order.
    deduped: list[str] = []
    seen = set()
    for value in values:
        normalized = os.path.abspath(os.path.expanduser(value))
        if normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def _resolve_media_pipeline_sources(source_override=None) -> list[str]:
    if source_override is not None:
        resolved = _normalize_pipeline_sources(source_override)
        if resolved:
            return resolved

    env_sources = _normalize_pipeline_sources(os.getenv("MEDIA_PIPELINE_SOURCES"))
    if env_sources:
        return env_sources

    return _normalize_pipeline_sources(os.getenv("MEDIA_PIPELINE_SOURCE", "/app/convert"))


def _pipeline_state_dir() -> Path:
    state_dir = os.getenv(MEDIA_PIPELINE_STATE_DIR_ENV, MEDIA_PIPELINE_STATE_DIR_DEFAULT)
    resolved = Path(os.path.expanduser(state_dir)).resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def _safe_read_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


def _safe_write_json(path: Path, payload: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        with tmp_path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        os.replace(tmp_path, path)
    except OSError:
        logger.warning("failed to persist media pipeline state file: %s", path)


def _scan_state_file_path(file_path: str) -> Path:
    digest = hashlib.sha1(file_path.encode("utf-8")).hexdigest()
    return _pipeline_state_dir() / "files" / f"{digest}.json"


def _load_scan_state(file_path: str) -> dict:
    return _safe_read_json(_scan_state_file_path(file_path))


def _save_scan_state(file_path: str, payload: dict) -> None:
    _safe_write_json(_scan_state_file_path(file_path), payload)


def _pipeline_lock_file_path() -> Path:
    return _pipeline_state_dir() / "dispatch.lock"


def _pipeline_task_lock_file_path() -> Path:
    return _pipeline_state_dir() / "run.lock"


def _set_pipeline_lock_file(payload: dict) -> None:
    _safe_write_json(_pipeline_lock_file_path(), payload)


def _delete_pipeline_lock_file() -> None:
    lock_path = _pipeline_lock_file_path()
    try:
        lock_path.unlink(missing_ok=True)
    except OSError:
        logger.warning("failed to delete media pipeline lock file: %s", lock_path)


def _delete_pipeline_task_lock_file() -> None:
    lock_path = _pipeline_task_lock_file_path()
    try:
        lock_path.unlink(missing_ok=True)
    except OSError:
        logger.warning("failed to delete media pipeline task lock file: %s", lock_path)


def _delete_lock_file(lock_path: Path) -> None:
    try:
        lock_path.unlink(missing_ok=True)
    except OSError:
        logger.warning("failed to delete media pipeline lock file: %s", lock_path)


# A live import rewrites its lock about once a minute, including while ffmpeg
# is silent. Reclaim after a few missed heartbeats. The cache TTL is hours and
# is not the filesystem reclaim window: a worker recreated mid-encode used to
# block every new import until that TTL expired.
_PIPELINE_LOCK_STALE_SECONDS_DEFAULT = 180
_PIPELINE_LOCK_STALE_SECONDS_MIN = 90


def _pipeline_lock_stale_after_seconds(lock_ttl: int) -> float:
    grace = float(
        _positive_env_int(
            "MEDIA_PIPELINE_LOCK_STALE_SECONDS",
            _PIPELINE_LOCK_STALE_SECONDS_DEFAULT,
            minimum=_PIPELINE_LOCK_STALE_SECONDS_MIN,
        )
    )
    try:
        ttl_window = float(lock_ttl) + 60.0
    except (TypeError, ValueError):
        ttl_window = grace
    if ttl_window < 1:
        ttl_window = 1.0
    # Short TTLs, including the ones tests pass, keep their old window.
    return min(grace, ttl_window)


def _acquire_lock_file(lock_path: Path, payload: dict, lock_ttl: int) -> bool:
    """
    Acquire cross-process filesystem lock.

    This keeps autoscan robust even when shared cache is unavailable.
    """
    now = time.time()

    for _ in range(2):
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            return True
        except FileExistsError:
            existing = _safe_read_json(lock_path)
            activity_at = existing.get("heartbeat_at", existing.get("started_at"))
            try:
                activity_at = float(activity_at) if activity_at is not None else None
            except (TypeError, ValueError):
                activity_at = None

            if activity_at is None:
                try:
                    activity_at = lock_path.stat().st_mtime
                except OSError:
                    activity_at = None

            stale_after = _pipeline_lock_stale_after_seconds(lock_ttl)
            if activity_at and (now - activity_at) > stale_after:
                logger.warning(
                    "media upload scan found stale filesystem lock %s "
                    "(age=%.1fs, stale_after=%.0fs), clearing",
                    lock_path,
                    now - activity_at,
                    stale_after,
                )
                _delete_lock_file(lock_path)
                continue
            return False
        except OSError:
            logger.warning("failed to acquire media pipeline filesystem lock: %s", lock_path)
            return False
    return False


def _acquire_pipeline_lock_file(payload: dict, lock_ttl: int) -> bool:
    return _acquire_lock_file(_pipeline_lock_file_path(), payload, lock_ttl)


def _acquire_pipeline_task_lock_file(payload: dict, lock_ttl: int) -> bool:
    return _acquire_lock_file(_pipeline_task_lock_file_path(), payload, lock_ttl)


def _local_cache_get(key: str, default=None):
    now = time.time()
    with _LOCAL_CACHE_FALLBACK_LOCK:
        entry = _LOCAL_CACHE_FALLBACK.get(key)
        if not entry:
            return default

        expires_at, value = entry
        if expires_at is not None and expires_at <= now:
            _LOCAL_CACHE_FALLBACK.pop(key, None)
            return default
        return value


def _local_cache_set(key: str, value, timeout: Optional[int] = None) -> bool:
    expires_at = None
    if timeout is not None:
        try:
            timeout_value = float(timeout)
        except (TypeError, ValueError):
            timeout_value = None
        if timeout_value is not None:
            expires_at = time.time() + timeout_value if timeout_value > 0 else time.time()

    with _LOCAL_CACHE_FALLBACK_LOCK:
        _LOCAL_CACHE_FALLBACK[key] = (expires_at, value)
    return True


def _local_cache_add(key: str, value, timeout: Optional[int] = None) -> bool:
    now = time.time()
    with _LOCAL_CACHE_FALLBACK_LOCK:
        entry = _LOCAL_CACHE_FALLBACK.get(key)
        if entry:
            expires_at, _ = entry
            if expires_at is None or expires_at > now:
                return False
            _LOCAL_CACHE_FALLBACK.pop(key, None)

        expires_at = None
        if timeout is not None:
            try:
                timeout_value = float(timeout)
            except (TypeError, ValueError):
                timeout_value = None
            if timeout_value is not None:
                expires_at = (
                    time.time() + timeout_value if timeout_value > 0 else time.time()
                )

        _LOCAL_CACHE_FALLBACK[key] = (expires_at, value)
    return True


def _local_cache_delete(key: str) -> None:
    with _LOCAL_CACHE_FALLBACK_LOCK:
        _LOCAL_CACHE_FALLBACK.pop(key, None)


def _cache_get(key: str, default=None):
    try:
        value = cache.get(key)
        return default if value is None else value
    except Exception as exc:
        logger.warning("media_pipeline cache.get failed for key=%s: %s", key, exc)
        return _local_cache_get(key, default)


def _cache_set(key: str, value, timeout: Optional[int] = None) -> bool:
    try:
        cache.set(key, value, timeout=timeout)
        return True
    except Exception as exc:
        logger.warning("media_pipeline cache.set failed for key=%s: %s", key, exc)
        return _local_cache_set(key, value, timeout=timeout)


def _cache_add(key: str, value, timeout: Optional[int] = None) -> bool:
    try:
        return bool(cache.add(key, value, timeout=timeout))
    except Exception as exc:
        logger.warning("media_pipeline cache.add failed for key=%s: %s", key, exc)
        return _local_cache_add(key, value, timeout=timeout)


def _cache_delete(key: str) -> None:
    try:
        cache.delete(key)
    except Exception as exc:
        logger.warning("media_pipeline cache.delete failed for key=%s: %s", key, exc)
        _local_cache_delete(key)


def _iter_candidate_media_files(source_dir: str, max_files: int = 5000):
    source_path = Path(source_dir)
    if not source_path.exists():
        return []

    from .ingest import completed
    found = []
    for path in source_path.rglob("*"):
        if len(found) >= max_files:
            break
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix in MEDIA_PIPELINE_IGNORE_SUFFIXES:
            continue
        if suffix not in MEDIA_PIPELINE_SUPPORTED_EXTENSIONS:
            continue
        # Skip hidden/system files and known temp artifacts.
        if path.name.startswith(".") or path.name.startswith("~"):
            continue
        if not completed(path):
            found.append(str(path))
    return found


_UPLOAD_PROGRESS_LINE = re.compile(r"\(\d+(?:\.\d+)?%\)\s*$")


def _pipeline_stdout_line_is_noise(line: str) -> bool:
    """True for S3 chunk-progress bars. Those lines are not import events."""
    return bool(_UPLOAD_PROGRESS_LINE.search(line.strip()))


def _heartbeat_pipeline_locks(lock_payload: dict, running_lock_ttl: int) -> None:
    now_hb = time.time()
    lock_payload["heartbeat_at"] = now_hb
    _safe_write_json(_pipeline_task_lock_file_path(), lock_payload)
    _set_pipeline_lock_file(lock_payload)
    _cache_set(
        MEDIA_PIPELINE_TASK_LOCK_KEY,
        lock_payload,
        timeout=running_lock_ttl,
    )
    _cache_set(
        MEDIA_PIPELINE_SCAN_LOCK_KEY,
        lock_payload,
        timeout=running_lock_ttl,
    )


def _iter_subprocess_lines(process, on_tick, tick_seconds: float = 5.0):
    """Yield stdout lines, including ones split by carriage return.

    Calls on_tick at least every tick_seconds so the pipeline lock stays
    fresh while ffmpeg is silent. A list-like stdout (used in tests) is
    iterated directly.
    """
    stream = process.stdout
    fileno = getattr(stream, "fileno", None)
    fd = None
    if fileno is not None:
        try:
            fd = fileno()
        except Exception:
            fd = None

    if not isinstance(fd, int):
        for raw_line in stream:
            on_tick()
            if isinstance(raw_line, bytes):
                line = raw_line.decode("utf-8", errors="replace")
            else:
                line = raw_line
            line = line.strip("\r\n")
            if line:
                yield line
        return

    buf = b""

    def emit_complete(buffer: bytes):
        lines = []
        while True:
            newline_at = buffer.find(b"\n")
            carriage_at = buffer.find(b"\r")
            cuts = [pos for pos in (newline_at, carriage_at) if pos >= 0]
            if not cuts:
                break
            cut = min(cuts)
            piece = buffer[:cut]
            buffer = buffer[cut + 1 :]
            if piece:
                lines.append(piece.decode("utf-8", errors="replace"))
        return lines, buffer

    while True:
        finished = process.poll() is not None
        readable, _, _ = select.select([fd], [], [], 0 if finished else tick_seconds)
        on_tick()
        if readable:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                chunk = b""
            if not chunk:
                lines, buf = emit_complete(buf + b"\n")
                for line in lines:
                    yield line
                break
            buf += chunk
            lines, buf = emit_complete(buf)
            for line in lines:
                yield line
            continue

        if finished:
            try:
                while True:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    buf += chunk
            except OSError:
                pass
            if buf:
                lines, _ = emit_complete(buf + b"\n")
                for line in lines:
                    yield line
            break


@shared_task(
    bind=True,
    max_retries=0,
    soft_time_limit=MEDIA_PIPELINE_TASK_SOFT_TIME_LIMIT_SECONDS,
    time_limit=MEDIA_PIPELINE_TASK_TIME_LIMIT_SECONDS,
)
def run_media_pipeline_task(
    self,
    source: Optional[Any] = None,
    working_dir: Optional[str] = None,
    skip_metadata: Optional[bool] = None,
    verify: Optional[bool] = None,
):
    """
    Execute `manage.py media_pipeline` from Celery worker.

    This task is intended to be triggered by `scan_media_uploads_task`
    only after files appear stable.
    """
    sources = _resolve_media_pipeline_sources(source_override=source)
    working_dir = working_dir or os.getenv("MEDIA_PIPELINE_WORKING_DIR", "/app/tmp")
    if skip_metadata is None:
        skip_metadata = _is_truthy(os.getenv("MEDIA_PIPELINE_SKIP_METADATA"), False)
    if verify is None:
        verify = _is_truthy(os.getenv("MEDIA_PIPELINE_VERIFY_MODE"), False)
    project_root = os.getenv(
        "MEDIA_PIPELINE_PROJECT_ROOT",
        str(Path(__file__).resolve().parents[1]),
    )
    running_lock_ttl = int(
        os.getenv("MEDIA_PIPELINE_RUNNING_LOCK_SECONDS", str(60 * 60 * 6))
    )
    watchdog_seconds = _positive_env_int(
        "MEDIA_PIPELINE_WATCHDOG_SECONDS",
        24 * 60 * 60,
        minimum=60 * 60,
    )

    if not sources:
        logger.info("automatic media_pipeline skipped: no sources configured")
        return {"status": "skipped", "reason": "no_sources_configured"}

    lock_payload = {
        "status": "running",
        "started_at": time.time(),
        "heartbeat_at": time.time(),
        "task_id": getattr(getattr(self, "request", None), "id", None),
        "sources": sources,
    }
    task_lock_acquired = _acquire_pipeline_task_lock_file(
        lock_payload, running_lock_ttl
    )
    if not task_lock_acquired:
        logger.info(
            "automatic media_pipeline skipped: another pipeline task is already running"
        )
        return {"status": "already_running", "sources": sources}

    _cache_set(
        MEDIA_PIPELINE_TASK_LOCK_KEY,
        lock_payload,
        timeout=running_lock_ttl,
    )
    _cache_set(
        MEDIA_PIPELINE_SCAN_LOCK_KEY,
        lock_payload,
        timeout=running_lock_ttl,
    )
    _set_pipeline_lock_file(lock_payload)

    started_at = time.time()
    try:
        source_results = []
        has_any_runnable_source = False

        for source_dir in sources:
            if not os.path.isdir(source_dir):
                logger.warning(
                    "media_pipeline source missing, skipping: %s",
                    source_dir,
                )
                source_results.append(
                    {"source": source_dir, "status": "skipped", "reason": "missing"}
                )
                continue

            has_any_runnable_source = True
            # `-u` => unbuffered stdout/stderr so we can stream pipeline progress
            # to the Celery worker logs in real time.
            command = [
                sys.executable,
                "-u",
                "manage.py",
                "media_pipeline",
                "--stable-only",
                "--source",
                source_dir,
                "--working-dir",
                working_dir,
            ]
            if skip_metadata:
                command.append("--skip-metadata")
            if verify:
                command.append("--verify")

            logger.info(
                "Starting automatic media_pipeline run for source=%s: %s",
                source_dir,
                " ".join(command),
            )

            source_started_at = time.time()
            output_tail: list[str] = []
            tail_max = 200
            timed_out = False
            return_code: Optional[int] = None
            child_env = os.environ.copy()
            child_env.setdefault("PYTHONUNBUFFERED", "1")
            child_env.setdefault("PYTHONIOENCODING", "utf-8")
            # Disable any interactive prompt path inside the pipeline.
            child_env.setdefault("MEDIA_PIPELINE_NON_INTERACTIVE", "1")

            try:
                process = subprocess.Popen(
                    command,
                    cwd=project_root,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    bufsize=0,
                    env=child_env,
                )
            except Exception as exc:
                logger.exception(
                    "Failed to spawn media_pipeline subprocess for source=%s: %s",
                    source_dir,
                    exc,
                )
                source_results.append(
                    {
                        "source": source_dir,
                        "status": "failed",
                        "exit_code": -1,
                        "error": str(exc),
                        "stdout_tail": "",
                        "stderr_tail": "",
                    }
                )
                continue

            try:
                assert process.stdout is not None
                last_progress_log = time.time()
                last_lock_heartbeat = time.time()

                def on_tick():
                    nonlocal timed_out, last_lock_heartbeat, last_progress_log
                    now_hb = time.time()
                    # Heartbeat even while ffmpeg is silent. A lock with no
                    # heartbeat for a few minutes is abandoned, and another
                    # import can take the same files.
                    if now_hb - last_lock_heartbeat > 60:
                        _heartbeat_pipeline_locks(lock_payload, running_lock_ttl)
                        last_lock_heartbeat = now_hb
                    if now_hb - last_progress_log > 60:
                        logger.info(
                            "[media_pipeline %s] still running (elapsed=%.1fs)",
                            source_dir,
                            now_hb - source_started_at,
                        )
                        last_progress_log = now_hb
                    if (not timed_out) and (
                        (now_hb - source_started_at) > watchdog_seconds
                    ):
                        logger.error(
                            "media_pipeline exceeded watchdog timeout (%ss) for source=%s, terminating",
                            watchdog_seconds,
                            source_dir,
                        )
                        timed_out = True
                        try:
                            process.kill()
                        except Exception:
                            pass

                for line in _iter_subprocess_lines(process, on_tick):
                    if timed_out:
                        break
                    if _pipeline_stdout_line_is_noise(line):
                        continue
                    output_tail.append(line)
                    if len(output_tail) > tail_max:
                        del output_tail[: len(output_tail) - tail_max]
                    logger.info("[media_pipeline %s] %s", source_dir, line)

                return_code = process.wait()
            except Exception as exc:
                logger.exception(
                    "Error while streaming media_pipeline output for source=%s: %s",
                    source_dir,
                    exc,
                )
                try:
                    process.kill()
                except Exception:
                    pass
                return_code = process.wait()

            duration_source = round(time.time() - source_started_at, 2)
            tail_text = "\n".join(output_tail)[-4000:]

            if timed_out:
                logger.error(
                    "media_pipeline timed out for source=%s after %.2fs",
                    source_dir,
                    duration_source,
                )
                source_results.append(
                    {
                        "source": source_dir,
                        "status": "failed",
                        "exit_code": return_code if return_code is not None else -1,
                        "duration_sec": duration_source,
                        "reason": "timeout",
                        "stdout_tail": tail_text,
                        "stderr_tail": "",
                    }
                )
                continue

            status = "success" if return_code == 0 else "failed"
            logger.info(
                "media_pipeline subprocess for source=%s finished status=%s exit_code=%s in %.2fs",
                source_dir,
                status,
                return_code,
                duration_source,
            )
            source_results.append(
                {
                    "source": source_dir,
                    "status": status,
                    "exit_code": return_code if return_code is not None else -1,
                    "duration_sec": duration_source,
                    "stdout_tail": tail_text,
                    "stderr_tail": "",
                }
            )

        duration = round(time.time() - started_at, 2)

        if not has_any_runnable_source:
            return {
                "status": "skipped",
                "reason": "all_sources_missing",
                "duration_sec": duration,
                "source_results": source_results,
            }

        failed_sources = [item for item in source_results if item["status"] == "failed"]
        success_sources = [item for item in source_results if item["status"] == "success"]

        if failed_sources and success_sources:
            logger.error(
                "media_pipeline partially failed for %s/%s sources in %.2fs",
                len(failed_sources),
                len(source_results),
                duration,
            )
            return {
                "status": "partial_failed",
                "duration_sec": duration,
                "source_results": source_results,
            }

        if failed_sources:
            logger.error(
                "media_pipeline failed for all sources in %.2fs",
                duration,
            )
            return {
                "status": "failed",
                "duration_sec": duration,
                "source_results": source_results,
            }

        logger.info(
            "media_pipeline completed successfully for %s source(s) in %.2fs",
            len(success_sources),
            duration,
        )
        return {
            "status": "success",
            "duration_sec": duration,
            "source_results": source_results,
        }
    finally:
        _cache_delete(MEDIA_PIPELINE_TASK_LOCK_KEY)
        _delete_pipeline_task_lock_file()
        _cache_delete(MEDIA_PIPELINE_SCAN_LOCK_KEY)
        _delete_pipeline_lock_file()


@shared_task(bind=True, max_retries=0)
def scan_media_uploads_task(self):
    """
    Periodically scan source folder and queue media pipeline only when files are stable.

    Stability criteria:
    - file age >= MEDIA_PIPELINE_MIN_FILE_AGE_SECONDS
    - same size and mtime for MEDIA_PIPELINE_STABLE_SCANS consecutive scans
    """
    sources = _resolve_media_pipeline_sources()
    min_file_age = int(os.getenv("MEDIA_PIPELINE_MIN_FILE_AGE_SECONDS", "45"))
    stable_scans = int(os.getenv("MEDIA_PIPELINE_STABLE_SCANS", "2"))
    max_files = int(os.getenv("MEDIA_PIPELINE_SCAN_MAX_FILES", "5000"))

    if not sources:
        logger.info("media upload scan skipped: no sources configured")
        return {"status": "skipped", "reason": "no_sources_configured"}

    now = time.time()
    all_candidates = 0
    ready_files = []
    ready_sources = set()
    existing_sources = []

    for source in sources:
        if not os.path.isdir(source):
            logger.info("media upload scan source missing: %s", source)
            continue
        existing_sources.append(source)

        candidates = _iter_candidate_media_files(source, max_files=max_files)
        all_candidates += len(candidates)

        for file_path in candidates:
            try:
                stat = os.stat(file_path)
            except OSError:
                continue

            # Ignore files too fresh (likely still uploading/copying).
            if now - stat.st_mtime < min_file_age:
                continue

            cache_key = _state_cache_key(file_path)
            previous_state = _cache_get(cache_key, {}) or _load_scan_state(file_path)

            same_snapshot = (
                previous_state.get("size") == stat.st_size
                and previous_state.get("mtime") == stat.st_mtime
                and previous_state.get("inode") == stat.st_ino
            )
            stable_hits = (
                int(previous_state.get("stable_hits", 0)) + 1 if same_snapshot else 1
            )

            next_state = {
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "inode": stat.st_ino,
                "stable_hits": stable_hits,
                "seen_at": now,
            }
            _cache_set(cache_key, next_state, timeout=60 * 60 * 12)
            _save_scan_state(file_path, next_state)

            if stable_hits >= stable_scans:
                ready_files.append(file_path)
                ready_sources.add(source)

    if not existing_sources:
        return {"status": "skipped", "reason": "source_missing", "sources": sources}

    if all_candidates == 0:
        logger.info(
            "media upload scan idle: no candidates found in sources=%s",
            existing_sources,
        )
        return {
            "status": "idle",
            "reason": "no_candidates",
            "sources": existing_sources,
        }

    if not ready_files:
        logger.info(
            "media upload scan waiting stability: sources=%s candidates=%s stable_ready=0",
            existing_sources,
            all_candidates,
        )
        return {
            "status": "waiting_stability",
            "sources": existing_sources,
            "candidates": all_candidates,
            "stable_ready": 0,
        }

    # Only one automatic pipeline run at a time.
    lock_ttl = int(os.getenv("MEDIA_PIPELINE_DISPATCH_LOCK_SECONDS", "900"))
    lock_payload = {
        "started_at": now,
        "ready_count": len(ready_files),
        "ready_sources": sorted(ready_sources),
    }
    lock_acquired = _acquire_pipeline_lock_file(lock_payload, lock_ttl)

    if not lock_acquired:
        logger.info(
            "media upload scan skipped: already running (stable_ready=%s)",
            len(ready_files),
        )
        return {
            "status": "already_running",
            "stable_ready": len(ready_files),
        }

    _cache_set(
        MEDIA_PIPELINE_SCAN_LOCK_KEY,
        lock_payload,
        timeout=lock_ttl,
    )

    try:
        task = run_media_pipeline_task.delay(source=sorted(ready_sources))
        logger.info(
            "Queued automatic media pipeline run (task=%s, ready_files=%s, sources=%s)",
            task.id,
            len(ready_files),
            sorted(ready_sources),
        )
        return {
            "status": "queued",
            "task_id": task.id,
            "sources": sorted(ready_sources),
            "stable_ready": len(ready_files),
        }
    except Exception:
        _cache_delete(MEDIA_PIPELINE_SCAN_LOCK_KEY)
        _delete_pipeline_lock_file()
        raise


AI_SUBTITLE_QUEUE_NAME = "subtitles_ai"
# Transcription model is env-tunable (any OpenAI-compatible STT model).
AI_SUBTITLE_MODEL = os.getenv("AI_SUBTITLE_MODEL", "whisper-1")
AI_SUBTITLE_STATUS_TTL_SECONDS = 60 * 60 * 24 * 7


def _subtitle_metric_incr(metric_name: str, increment: int = 1):
    key = f"ai_subtitle:metrics:{metric_name}"
    current = int(_cache_get(key, 0) or 0)
    _cache_set(key, current + int(increment), timeout=AI_SUBTITLE_STATUS_TTL_SECONDS)


def _subtitle_lock_key(content_type: str, content_hash: str, language: str) -> str:
    return f"ai_subtitle:lock:{content_type}:{content_hash}:{language}"


def _subtitle_queue_kwargs(content_type: str, target) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {
        "content_type": content_type,
        "content_hash": target.hash,
    }
    if content_type == "movie":
        kwargs["movie"] = target
    else:
        kwargs["episode"] = target
    return kwargs


def _mark_track_failed(track: AISubtitleTrack, error_message: str):
    track.status = "failed"
    track.error_message = (error_message or "")[:1000]
    track.finished_at = timezone.now()
    track.save(
        update_fields=[
            "status",
            "error_message",
            "finished_at",
            "updated_date",
        ]
    )


@shared_task(
    bind=True,
    max_retries=0,
    queue=AI_SUBTITLE_QUEUE_NAME,
    soft_time_limit=40 * 60,
    time_limit=45 * 60,
)
def generate_ai_subtitle_track(
    self,
    content_type: str,
    content_hash: str,
    language: str = "pt",
):
    """
    Generate AI subtitles for movies and episodes with idempotency, resume, and reuse.
    """
    import tempfile

    from django.conf import settings
    from openai import OpenAI

    language = validate_subtitle_language(language)
    content_type = (content_type or "").strip().lower()

    lock_ttl = int(os.getenv("AI_SUBTITLE_LOCK_TTL_SECONDS", "7200"))
    lock_key = _subtitle_lock_key(content_type, content_hash, language)
    lock_acquired = _cache_add(
        lock_key,
        {"task_id": getattr(self.request, "id", None), "started_at": time.time()},
        timeout=lock_ttl,
    )
    if not lock_acquired:
        logger.info(
            "ai_subtitle lock already acquired",
            extra={
                "content_type": content_type,
                "content_hash": content_hash,
                "language": language,
            },
        )
        return {
            "status": "already_processing",
            "content_type": content_type,
            "content_hash": content_hash,
            "language": language,
        }

    _subtitle_metric_incr("jobs_started")
    track = None
    try:
        target = resolve_ai_subtitle_target(content_type, content_hash)
        track_lookup = {
            "language": language,
            **_subtitle_queue_kwargs(content_type, target),
        }

        with transaction.atomic():
            track, _ = AISubtitleTrack.objects.select_for_update().get_or_create(
                defaults={
                    "status": "pending",
                    "progress": 0,
                    "duration": resolve_target_duration(target),
                    "source_type": "ai_generated",
                    "provider": "openai",
                    "model": AI_SUBTITLE_MODEL,
                    "version": "v2",
                    "error_message": "",
                },
                **track_lookup,
            )

        if track.status == "completed":
            _subtitle_metric_incr("cache_hits")
            return {
                "status": "already_completed",
                "track_id": track.id,
                "content_type": content_type,
                "content_hash": content_hash,
                "language": language,
                "source_type": track.source_type,
            }

        checkpoint_total_chunks = int(track.total_chunks or 0)
        checkpoint_processed_chunks = int(track.processed_chunks or 0)
        can_resume_checkpoint = (
            checkpoint_total_chunks > 0
            and 0 < checkpoint_processed_chunks < checkpoint_total_chunks
        )
        should_restart_from_zero = (
            track.status in {"pending", "processing", "failed"}
            and not can_resume_checkpoint
        )
        if should_restart_from_zero and (
            checkpoint_total_chunks > 0
            or checkpoint_processed_chunks > 0
            or track.progress > 0
            or bool(track.cues)
        ):
            # If a previous attempt ended without a usable checkpoint, force a clean
            # restart so reruns do not get stuck at processed_chunks == total_chunks.
            track.cues = []
            track.total_chunks = 0
            track.processed_chunks = 0
            track.progress = 0
            track.finished_at = None
            track.save(
                update_fields=[
                    "cues",
                    "total_chunks",
                    "processed_chunks",
                    "progress",
                    "finished_at",
                    "updated_date",
                ]
            )

        existing_subtitle = resolve_subtitle_for_language(target, language)
        if existing_subtitle:
            try:
                cues, subtitle_url = build_track_payload_from_existing_subtitle(
                    existing_subtitle
                )
            except Exception as exc:
                _mark_track_failed(
                    track,
                    f"failed to reuse existing subtitle ({language}): {str(exc)}",
                )
                _subtitle_metric_incr("jobs_failed")
                return {
                    "status": "failed",
                    "track_id": track.id,
                    "content_type": content_type,
                    "content_hash": content_hash,
                    "language": language,
                    "error": track.error_message,
                }

            track.cues = cues
            track.status = "completed"
            track.source_type = "existing_subtitle"
            track.progress = 100
            track.total_chunks = 0
            track.processed_chunks = 0
            track.error_message = ""
            track.started_at = timezone.now()
            track.finished_at = timezone.now()
            track.duration = resolve_target_duration(target)
            track.provider = "existing_subtitle"
            track.model = "local_parse"
            track.version = "v2"
            track.save()

            _subtitle_metric_incr("reuse_hits")
            _subtitle_metric_incr("jobs_completed")
            logger.info(
                "ai_subtitle reused existing subtitle",
                extra={
                    "track_id": track.id,
                    "content_type": content_type,
                    "content_hash": content_hash,
                    "language": language,
                    "subtitle_url": subtitle_url,
                    "cues_count": len(cues),
                },
            )
            return {
                "status": "reused_existing",
                "track_id": track.id,
                "content_type": content_type,
                "content_hash": content_hash,
                "language": language,
                "total_cues": len(cues),
            }

        media_url = resolve_target_media_url(target)
        duration = resolve_target_duration(target)

        if not settings.AI_SUBTITLE_GENERATION_ENABLED:
            raise ValueError("Transcription disabled")
        cap = settings.AI_SUBTITLE_MAX_MINUTES
        if cap and (duration <= 0 or duration > cap * 60):
            raise ValueError("Outside transcription time budget")

        configured_openai_key = getattr(settings, "OPENAI_API_KEY", None)
        api_key = (
            (configured_openai_key.strip() if isinstance(configured_openai_key, str) else configured_openai_key)
            or os.getenv("OPENAI_API_KEY")
            or os.getenv("OPENAI_KEY")
        )
        if not api_key:
            raise ValueError("OPENAI_API_KEY not configured")

        chunk_duration = max(5, min(600, int(os.getenv("AI_SUBTITLE_CHUNK_DURATION_SECONDS", "60"))))
        chunk_retries = int(os.getenv("AI_SUBTITLE_CHUNK_RETRIES", "3"))
        min_success_ratio = float(os.getenv("AI_SUBTITLE_MIN_SUCCESS_RATIO", "0.8"))
        min_total_cues = int(os.getenv("AI_SUBTITLE_MIN_TOTAL_CUES", "3"))
        retry_backoff_base = float(os.getenv("AI_SUBTITLE_CHUNK_RETRY_BASE_SECONDS", "1"))

        total_chunks = max(
            1,
            int(duration // chunk_duration) + (1 if (duration % chunk_duration) else 0),
        )
        processed_start_idx = min(max(int(track.processed_chunks or 0), 0), total_chunks)
        all_cues = list(track.cues or [])

        track.status = "processing"
        track.source_type = "ai_generated"
        track.provider = "openai"
        track.model = AI_SUBTITLE_MODEL
        track.version = "v2"
        track.error_message = ""
        track.duration = duration
        track.total_chunks = total_chunks
        if not track.started_at:
            track.started_at = timezone.now()
        track.save(
            update_fields=[
                "status",
                "source_type",
                "provider",
                "model",
                "version",
                "error_message",
                "duration",
                "total_chunks",
                "started_at",
                "updated_date",
            ]
        )

        client = OpenAI(api_key=api_key)
        failed_chunks = 0

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            audio_path = temp_path / "audio.wav"

            extract_cmd = [
                "ffmpeg",
                "-i",
                media_url,
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "wav",
                str(audio_path),
            ]
            extract_result = subprocess.run(
                extract_cmd,
                capture_output=True,
                text=True,
                timeout=int(os.getenv("AI_SUBTITLE_EXTRACT_TIMEOUT_SECONDS", "900")),
            )
            if extract_result.returncode != 0:
                raise RuntimeError(
                    f"ffmpeg audio extraction failed: {extract_result.stderr[-400:]}"
                )

            for chunk_index in range(processed_start_idx, total_chunks):
                start_time = chunk_index * chunk_duration
                chunk_path = temp_path / f"chunk_{chunk_index}.wav"
                chunk_cmd = [
                    "ffmpeg",
                    "-i",
                    str(audio_path),
                    "-ss",
                    str(start_time),
                    "-t",
                    str(chunk_duration),
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-f",
                    "wav",
                    str(chunk_path),
                ]
                chunk_result = subprocess.run(
                    chunk_cmd,
                    capture_output=True,
                    text=True,
                    timeout=int(os.getenv("AI_SUBTITLE_CHUNK_EXTRACT_TIMEOUT_SECONDS", "120")),
                )
                if chunk_result.returncode != 0:
                    failed_chunks += 1
                    logger.warning(
                        "ai_subtitle chunk extraction failed",
                        extra={
                            "track_id": track.id,
                            "content_type": content_type,
                            "content_hash": content_hash,
                            "language": language,
                            "chunk_index": chunk_index,
                        },
                    )
                elif not chunk_path.exists() or chunk_path.stat().st_size < 1000:
                    failed_chunks += 1
                else:
                    transcript = None
                    last_error = None
                    for attempt in range(chunk_retries):
                        try:
                            with open(chunk_path, "rb") as audio_file:
                                transcript = client.audio.transcriptions.create(
                                    model=AI_SUBTITLE_MODEL,
                                    file=audio_file,
                                    response_format="verbose_json",
                                    language=language,
                                )
                            break
                        except Exception as exc:
                            last_error = exc
                            if attempt + 1 < chunk_retries:
                                time.sleep(retry_backoff_base * (2**attempt))
                                continue

                    if transcript is None:
                        failed_chunks += 1
                        logger.error(
                            "ai_subtitle transcription failed",
                            extra={
                                "track_id": track.id,
                                "content_type": content_type,
                                "content_hash": content_hash,
                                "language": language,
                                "chunk_index": chunk_index,
                                "error": str(last_error) if last_error else "unknown",
                            },
                        )
                    else:
                        for segment in getattr(transcript, "segments", []) or []:
                            segment_text = (getattr(segment, "text", "") or "").strip()
                            if not segment_text:
                                continue
                            all_cues.append(
                                {
                                    "start": float(start_time + float(segment.start)),
                                    "end": float(start_time + float(segment.end)),
                                    "text": segment_text,
                                }
                            )

                if chunk_path.exists():
                    chunk_path.unlink()

                track.processed_chunks = chunk_index + 1
                track.progress = int((track.processed_chunks / total_chunks) * 100)
                track.cues = all_cues
                track.save(
                    update_fields=[
                        "processed_chunks",
                        "progress",
                        "cues",
                        "updated_date",
                    ]
                )

        successful_chunks = max(total_chunks - failed_chunks, 0)
        success_ratio = successful_chunks / max(total_chunks, 1)
        if success_ratio < min_success_ratio or len(all_cues) < min_total_cues:
            _mark_track_failed(
                track,
                (
                    "insufficient subtitle quality: "
                    f"success_ratio={success_ratio:.2f}, "
                    f"failed_chunks={failed_chunks}, "
                    f"total_cues={len(all_cues)}"
                ),
            )
            _subtitle_metric_incr("jobs_failed")
            return {
                "status": "failed",
                "track_id": track.id,
                "content_type": content_type,
                "content_hash": content_hash,
                "language": language,
                "error": track.error_message,
            }

        track.cues = all_cues
        track.status = "completed"
        track.progress = 100
        track.error_message = ""
        track.finished_at = timezone.now()
        track.save(
            update_fields=[
                "cues",
                "status",
                "progress",
                "error_message",
                "finished_at",
                "updated_date",
            ]
        )
        _subtitle_metric_incr("jobs_completed")

        logger.info(
            "ai_subtitle completed",
            extra={
                "track_id": track.id,
                "content_type": content_type,
                "content_hash": content_hash,
                "language": language,
                "total_chunks": total_chunks,
                "failed_chunks": failed_chunks,
                "cues_count": len(all_cues),
                "success_ratio": round(success_ratio, 4),
            },
        )
        return {
            "status": "success",
            "track_id": track.id,
            "content_type": content_type,
            "content_hash": content_hash,
            "language": language,
            "total_cues": len(all_cues),
            "failed_chunks": failed_chunks,
        }
    except (Movie.DoesNotExist, Episode.DoesNotExist):
        _subtitle_metric_incr("jobs_failed")
        return {
            "status": "error",
            "content_type": content_type,
            "content_hash": content_hash,
            "language": language,
            "error": "content not found",
        }
    except Exception as exc:
        _subtitle_metric_incr("jobs_failed")
        logger.exception(
            "ai_subtitle fatal error for %s:%s [%s]",
            content_type,
            content_hash,
            language,
        )
        if track is not None:
            _mark_track_failed(track, str(exc))
            return {
                "status": "error",
                "track_id": track.id,
                "content_type": content_type,
                "content_hash": content_hash,
                "language": language,
                "error": str(exc),
            }
        return {
            "status": "error",
            "content_type": content_type,
            "content_hash": content_hash,
            "language": language,
            "error": str(exc),
        }
    finally:
        _cache_delete(lock_key)


@shared_task(
    bind=True,
    max_retries=0,
    queue=AI_SUBTITLE_QUEUE_NAME,
)
def generate_realtime_subtitle(self, movie_hash: str, language: str = "pt"):
    """
    Backward-compatible wrapper for legacy callers.
    """
    return generate_ai_subtitle_track(
        content_type="movie",
        content_hash=movie_hash,
        language=language,
    )


@shared_task(bind=True, max_retries=0)
def monitor_ai_subtitle_tracks_task(self):
    """
    Monitor subtitle track health and fail stale processing jobs.
    """
    stale_after_seconds = int(os.getenv("AI_SUBTITLE_STALE_SECONDS", "3600"))
    stale_before = timezone.now() - timedelta(seconds=stale_after_seconds)

    stale_tracks_qs = AISubtitleTrack.objects.filter(
        status="processing",
        updated_date__lt=stale_before,
    )
    stale_ids = list(stale_tracks_qs.values_list("id", flat=True))
    stale_count = len(stale_ids)

    if stale_count:
        stale_tracks_qs.update(
            status="failed",
            error_message="processing timeout exceeded",
            finished_at=timezone.now(),
        )
        _subtitle_metric_incr("jobs_failed", stale_count)
        logger.warning(
            "ai_subtitle marked stale tracks as failed (count=%s, ids=%s)",
            stale_count,
            stale_ids[:20],
        )

    pending_count = AISubtitleTrack.objects.filter(status="pending").count()
    processing_count = AISubtitleTrack.objects.filter(status="processing").count()
    failed_count = AISubtitleTrack.objects.filter(status="failed").count()

    logger.info(
        "ai_subtitle health check pending=%s processing=%s failed=%s stale_failed=%s",
        pending_count,
        processing_count,
        failed_count,
        stale_count,
    )

    return {
        "status": "ok",
        "pending": pending_count,
        "processing": processing_count,
        "failed": failed_count,
        "stale_failed": stale_count,
    }
