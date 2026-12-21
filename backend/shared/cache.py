"""
Redis Cache System for Johnflix
Intelligent caching with user-aware and shared strategies

Cache Layers:
1. Global Cache - Shared across all users (content lists, genres, tags)
2. User Cache - Per-user data (watchlist, progress, recommendations)
3. Personalized Views - Hybrid approach (global data + user-specific overlay)

Cache Invalidation:
- Time-based TTL (Time To Live)
- Event-based invalidation (on content update/delete)
- Smart versioning for cache busting
"""

import hashlib
import json
import pickle
from functools import wraps
from typing import Any, Callable, Optional

import redis
from django.conf import settings


class RedisCache:
    """
    Intelligent Redis cache manager with multi-layer caching strategy
    """

    # Default TTL values (in seconds)
    TTL_SHORT = 60 * 5  # 5 minutes - for frequently changing data
    TTL_MEDIUM = 60 * 15  # 15 minutes - for semi-static data
    TTL_LONG = 60 * 60  # 1 hour - for static data
    TTL_VERY_LONG = 60 * 60 * 24  # 24 hours - for rarely changing data

    def __init__(self):
        """Initialize Redis connection"""
        key_prefix = getattr(settings, "CACHE_KEY_PREFIX", "nova")
        self.key_prefix = key_prefix
        self.PREFIX_GLOBAL = f"{key_prefix}:global:"  # Shared across all users
        self.PREFIX_USER = f"{key_prefix}:user:"  # User-specific data
        self.PREFIX_CONTENT = f"{key_prefix}:content:"  # Content-specific data
        self.PREFIX_LIST = f"{key_prefix}:list:"  # List/collection data
        self.PREFIX_LOCK = f"{key_prefix}:lock:"  # Distributed locks

        redis_url = getattr(settings, "REDIS_URL", None)
        if redis_url:
            self.redis_client = redis.Redis.from_url(
                redis_url,
                decode_responses=False,  # We'll handle encoding/decoding
                socket_connect_timeout=5,
                socket_timeout=5,
            )
        else:
            self.redis_client = redis.Redis(
                host=getattr(settings, "REDIS_HOST", "redis"),
                port=getattr(settings, "REDIS_PORT", 6379),
                db=getattr(settings, "REDIS_DB", 0),
                decode_responses=False,
                socket_connect_timeout=5,
                socket_timeout=5,
            )
        self.enabled = not getattr(settings, "DEMO_MODE", False) and self._check_connection()

    def _check_connection(self) -> bool:
        """Check if Redis is available"""
        try:
            self.redis_client.ping()
            return True
        except (redis.ConnectionError, redis.TimeoutError):
            print("⚠️  Redis not available, caching disabled")
            return False

    def _serialize(self, value: Any) -> bytes:
        """Serialize Python object to bytes"""
        return pickle.dumps(value)

    def _deserialize(self, value: bytes) -> Any:
        """Deserialize bytes to Python object"""
        if value is None:
            return None
        return pickle.loads(value)

    def _make_key(self, prefix: str, *parts: str) -> str:
        """
        Create cache key with prefix and parts
        Example: _make_key("global", "movies", "page:1") -> "jf:global:movies:page:1"
        """
        key_parts = [prefix] + [str(p) for p in parts if p]
        return ":".join(key_parts)

    def _hash_params(self, params: dict) -> str:
        """
        Create hash from parameters for cache key
        Useful for query parameters, filters, etc.
        """
        if not params:
            return "default"

        # Sort keys for consistent hashing
        sorted_params = json.dumps(params, sort_keys=True)
        return hashlib.md5(sorted_params.encode()).hexdigest()[:12]

    # ==================== BASIC OPERATIONS ====================

    def get(self, key: str) -> Optional[Any]:
        """Get value from cache"""
        if not self.enabled:
            return None

        try:
            value = self.redis_client.get(key)
            return self._deserialize(value)
        except Exception as e:
            print(f"Cache get error: {e}")
            return None

    def set(
        self, key: str, value: Any, ttl: Optional[int] = None, nx: bool = False
    ) -> bool:
        """
        Set value in cache

        Args:
            key: Cache key
            value: Value to cache
            ttl: Time to live in seconds (None = no expiration)
            nx: Only set if key doesn't exist (useful for locks)
        """
        if not self.enabled:
            return False

        try:
            serialized = self._serialize(value)
            if nx:
                # SET with NX flag (only if not exists)
                return bool(self.redis_client.set(key, serialized, ex=ttl, nx=True))
            else:
                if ttl:
                    return bool(self.redis_client.setex(key, ttl, serialized))
                else:
                    return bool(self.redis_client.set(key, serialized))
        except Exception as e:
            print(f"Cache set error: {e}")
            return False

    def delete(self, *keys: str) -> int:
        """Delete one or more keys"""
        if not self.enabled or not keys:
            return 0

        try:
            return self.redis_client.delete(*keys)
        except Exception as e:
            print(f"Cache delete error: {e}")
            return 0

    def delete_pattern(self, pattern: str) -> int:
        """
        Delete all keys matching pattern
        Example: delete_pattern("jf:user:123:*")
        """
        if not self.enabled:
            return 0

        try:
            deleted = 0
            batch = []
            # SCAN instead of KEYS: non-blocking on large keyspaces
            for key in self.redis_client.scan_iter(match=pattern, count=500):
                batch.append(key)
                if len(batch) >= 500:
                    deleted += self.redis_client.delete(*batch)
                    batch = []
            if batch:
                deleted += self.redis_client.delete(*batch)
            return deleted
        except Exception as e:
            print(f"Cache delete pattern error: {e}")
            return 0

    def exists(self, key: str) -> bool:
        """Check if key exists"""
        if not self.enabled:
            return False

        try:
            return bool(self.redis_client.exists(key))
        except Exception as e:
            print(f"Cache exists error: {e}")
            return False

    def ttl(self, key: str) -> int:
        """Get remaining TTL for key (-1 = no expiration, -2 = doesn't exist)"""
        if not self.enabled:
            return -2

        try:
            return self.redis_client.ttl(key)
        except Exception as e:
            print(f"Cache TTL error: {e}")
            return -2

    def clear_all(self) -> int:
        """
        Clear ALL cache entries (use with caution!)
        This is called by media_pipeline after importing content.

        Returns:
            Number of keys deleted
        """
        if not self.enabled:
            return 0

        try:
            # Delete all keys under our prefix (SCAN: non-blocking)
            deleted = self.delete_pattern(f"{self.key_prefix}:*")
            if deleted:
                print(f"✓ Cleared {deleted} cache entries")
            return deleted
        except Exception as e:
            print(f"Cache clear_all error: {e}")
            return 0

    # ==================== GLOBAL CACHE (SHARED) ====================

    def get_global(self, resource: str, params: Optional[dict] = None) -> Optional[Any]:
        """
        Get from global cache (shared across all users)

        Use for:
        - Content lists (movies, series)
        - Genres, tags
        - Public playlists
        - Content details
        """
        param_hash = self._hash_params(params) if params else "default"
        key = self._make_key(self.PREFIX_GLOBAL, resource, param_hash)
        return self.get(key)

    def set_global(
        self,
        resource: str,
        value: Any,
        params: Optional[dict] = None,
        ttl: int = TTL_MEDIUM,
    ) -> bool:
        """Set in global cache"""
        param_hash = self._hash_params(params) if params else "default"
        key = self._make_key(self.PREFIX_GLOBAL, resource, param_hash)
        return self.set(key, value, ttl)

    def invalidate_global(self, resource: str) -> int:
        """Invalidate all global cache entries for a resource"""
        pattern = self._make_key(self.PREFIX_GLOBAL, resource, "*")
        return self.delete_pattern(pattern)

    # ==================== USER CACHE (PERSONALIZED) ====================

    def get_user(
        self, user_id: int, resource: str, params: Optional[dict] = None
    ) -> Optional[Any]:
        """
        Get from user cache

        Use for:
        - Watchlist
        - Watch progress
        - User recommendations
        - User-specific filters
        """
        param_hash = self._hash_params(params) if params else "default"
        key = self._make_key(self.PREFIX_USER, str(user_id), resource, param_hash)
        return self.get(key)

    def set_user(
        self,
        user_id: int,
        resource: str,
        value: Any,
        params: Optional[dict] = None,
        ttl: int = TTL_SHORT,
    ) -> bool:
        """Set in user cache"""
        param_hash = self._hash_params(params) if params else "default"
        key = self._make_key(self.PREFIX_USER, str(user_id), resource, param_hash)
        return self.set(key, value, ttl)

    def invalidate_user(self, user_id: int, resource: Optional[str] = None) -> int:
        """
        Invalidate user cache

        Args:
            user_id: User ID
            resource: Specific resource to invalidate (None = all user cache)
        """
        if resource:
            pattern = self._make_key(self.PREFIX_USER, str(user_id), resource, "*")
        else:
            pattern = self._make_key(self.PREFIX_USER, str(user_id), "*")
        return self.delete_pattern(pattern)

    # ==================== CONTENT CACHE ====================

    def get_content(self, content_hash: str) -> Optional[Any]:
        """Get content details from cache"""
        key = self._make_key(self.PREFIX_CONTENT, content_hash)
        return self.get(key)

    def set_content(self, content_hash: str, value: Any, ttl: int = TTL_LONG) -> bool:
        """Cache content details"""
        key = self._make_key(self.PREFIX_CONTENT, content_hash)
        return self.set(key, value, ttl)

    def invalidate_content(self, content_hash: str) -> int:
        """Invalidate content cache"""
        key = self._make_key(self.PREFIX_CONTENT, content_hash)
        return self.delete(key)

    # ==================== LIST CACHE (PAGINATED) ====================

    def get_list(
        self, list_type: str, page: int = 1, params: Optional[dict] = None
    ) -> Optional[Any]:
        """
        Get paginated list from cache

        Use for:
        - Movie lists
        - Search results
        - Genre/tag filtered lists
        """
        param_hash = self._hash_params(params) if params else "default"
        key = self._make_key(self.PREFIX_LIST, list_type, f"page:{page}", param_hash)
        return self.get(key)

    def set_list(
        self,
        list_type: str,
        value: Any,
        page: int = 1,
        params: Optional[dict] = None,
        ttl: int = TTL_MEDIUM,
    ) -> bool:
        """Cache paginated list"""
        param_hash = self._hash_params(params) if params else "default"
        key = self._make_key(self.PREFIX_LIST, list_type, f"page:{page}", param_hash)
        return self.set(key, value, ttl)

    def invalidate_list(self, list_type: str) -> int:
        """Invalidate all pages of a list"""
        pattern = self._make_key(self.PREFIX_LIST, list_type, "*")
        return self.delete_pattern(pattern)

    # ==================== DISTRIBUTED LOCK ====================

    def acquire_lock(self, lock_name: str, timeout: int = 10) -> bool:
        """
        Acquire distributed lock

        Use for:
        - Preventing race conditions
        - Cache stampede protection
        """
        key = self._make_key(self.PREFIX_LOCK, lock_name)
        return self.set(key, "1", ttl=timeout, nx=True)

    def release_lock(self, lock_name: str) -> int:
        """Release distributed lock"""
        key = self._make_key(self.PREFIX_LOCK, lock_name)
        return self.delete(key)

    # ==================== CACHE STATISTICS ====================

    def get_stats(self) -> dict:
        """Get cache statistics"""
        if not self.enabled:
            return {"enabled": False}

        try:
            info = self.redis_client.info("stats")
            return {
                "enabled": True,
                "total_keys": self.redis_client.dbsize(),
                "hits": info.get("keyspace_hits", 0),
                "misses": info.get("keyspace_misses", 0),
                "hit_rate": self._calculate_hit_rate(
                    info.get("keyspace_hits", 0), info.get("keyspace_misses", 0)
                ),
            }
        except Exception as e:
            print(f"Cache stats error: {e}")
            return {"enabled": False, "error": str(e)}

    def _calculate_hit_rate(self, hits: int, misses: int) -> float:
        """Calculate cache hit rate percentage"""
        total = hits + misses
        if total == 0:
            return 0.0
        return round((hits / total) * 100, 2)

    # ==================== CACHE WARMING ====================

    def warm_cache(self, func: Callable, key: str, ttl: int = TTL_MEDIUM) -> Any:
        """
        Warm cache if empty (cache stampede protection)

        Uses distributed lock to ensure only one process warms the cache
        """
        # Check cache first
        cached = self.get(key)
        if cached is not None:
            return cached

        # Try to acquire lock
        lock_name = f"warm:{key}"
        if self.acquire_lock(lock_name, timeout=30):
            try:
                # Double-check cache (another process might have warmed it)
                cached = self.get(key)
                if cached is not None:
                    return cached

                # Warm cache
                result = func()
                self.set(key, result, ttl)
                return result
            finally:
                self.release_lock(lock_name)
        else:
            # Lock is held by another process, wait and retry
            import time

            time.sleep(0.1)
            return self.get(key) or func()


# ==================== DECORATORS ====================


def cache_global(
    resource: str, ttl: int = RedisCache.TTL_MEDIUM, use_params: bool = True
):
    """
    Decorator for global cache (shared across users)

    Example:
        @cache_global("movies:list", ttl=900)
        def get_movies(page=1, genre=None):
            return Movie.objects.filter(...)
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            cache_manager = RedisCache()

            # Build params for cache key
            params = None
            if use_params and kwargs:
                # Filter out user-specific params
                params = {
                    k: v
                    for k, v in kwargs.items()
                    if k not in ["request", "user", "user_id"]
                }

            # Try to get from cache
            cached = cache_manager.get_global(resource, params)
            if cached is not None:
                return cached

            # Execute function and cache result
            result = func(*args, **kwargs)
            cache_manager.set_global(resource, result, params, ttl)
            return result

        return wrapper

    return decorator


def cache_user(resource: str, ttl: int = RedisCache.TTL_SHORT, use_params: bool = True):
    """
    Decorator for user-specific cache

    Example:
        @cache_user("watchlist", ttl=300)
        def get_user_watchlist(user_id):
            return Watchlist.objects.filter(user_id=user_id)
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            cache_manager = RedisCache()

            # Extract user_id from args/kwargs
            user_id = kwargs.get("user_id") or (args[0] if args else None)
            if not user_id:
                # Can't cache without user_id
                return func(*args, **kwargs)

            # Build params for cache key
            params = None
            if use_params and kwargs:
                params = {
                    k: v for k, v in kwargs.items() if k not in ["user_id", "request"]
                }

            # Try to get from cache
            cached = cache_manager.get_user(user_id, resource, params)
            if cached is not None:
                return cached

            # Execute function and cache result
            result = func(*args, **kwargs)
            cache_manager.set_user(user_id, resource, result, params, ttl)
            return result

        return wrapper

    return decorator


def cache_content(ttl: int = RedisCache.TTL_LONG):
    """
    Decorator for content-specific cache

    Example:
        @cache_content(ttl=3600)
        def get_movie_details(movie_hash):
            return Movie.objects.get(hash=movie_hash)
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            cache_manager = RedisCache()

            # Extract content hash from args/kwargs
            content_hash = (
                kwargs.get("hash")
                or kwargs.get("content_hash")
                or (args[0] if args else None)
            )
            if not content_hash:
                return func(*args, **kwargs)

            # Try to get from cache
            cached = cache_manager.get_content(content_hash)
            if cached is not None:
                return cached

            # Execute function and cache result
            result = func(*args, **kwargs)
            cache_manager.set_content(content_hash, result, ttl)
            return result

        return wrapper

    return decorator


# ==================== SINGLETON INSTANCE ====================

# Global cache manager instance
redis_cache = RedisCache()
