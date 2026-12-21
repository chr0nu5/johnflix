import os
import sys
from datetime import timedelta
from pathlib import Path

import dj_database_url
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_list(name: str, default: str = "") -> list:
    """Parse a comma- or space-separated env var into a list."""
    raw = os.environ.get(name, default)
    return [item for item in raw.replace(",", " ").split() if item]


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


SECRET_KEY = os.environ.get("SECRET_KEY") or get_random_secret_key()
DEBUG = _env_bool("DEBUG", False)
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", "localhost 127.0.0.1 [::1]")

# ---------------------------------------------------------------------------
# Brand / white-label (NOVA by default; each instance can rebrand via env)
# ---------------------------------------------------------------------------
BRAND_NAME = os.environ.get("BRAND_NAME", "JohnFLIX")
BRAND_TAGLINE = os.environ.get("BRAND_TAGLINE", "Cinema no seu tempo")
BRAND_LOGO_URL = os.environ.get("BRAND_LOGO_URL", "")
BRAND_ICON_URL = os.environ.get("BRAND_ICON_URL", "")

# ---------------------------------------------------------------------------
# AI agent (any OpenAI-compatible API; agent is disabled without an API key)
# ---------------------------------------------------------------------------
AI_SUBTITLE_GENERATION_ENABLED = os.getenv("AI_SUBTITLE_GENERATION_ENABLED", "true").lower() in ("true", "yes", "1")
AI_SUBTITLE_MAX_MINUTES = max(0, int(os.getenv("AI_SUBTITLE_MAX_MINUTES", "0")))
OPENAI_KEY = os.environ.get("OPENAI_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", OPENAI_KEY)
# Server-only, optional read-only mount. Never import arbitrary env vars from this file.
_agent_file = os.getenv("AGENT_CONFIG_FILE")
_agent_options = {}
if _agent_file and "test" not in sys.argv:
    for _line in Path(_agent_file).read_text().splitlines():
        if _line.startswith(("AGENT_API_KEY=", "AGENT_MODEL=", "AGENT_MONTHLY_USD=")):
            _name, _value = _line.split("=", 1)
            _agent_options[_name] = _value.strip()
AGENT_API_KEY = _agent_options.get("AGENT_API_KEY", os.environ.get("AGENT_API_KEY", OPENAI_API_KEY))
AGENT_DEV_SSH = os.getenv("AGENT_DEV_SSH", "") if DEBUG and "test" not in sys.argv else ""
AGENT_BASE_URL = "https://api.openai.com/v1" if _agent_file else os.environ.get("AGENT_BASE_URL", "https://api.openai.com/v1")
AGENT_MODEL = _agent_options.get("AGENT_MODEL", os.environ.get("AGENT_MODEL", "gpt-6-luna"))
AGENT_MONTHLY_USD = _agent_options.get("AGENT_MONTHLY_USD", os.getenv("AGENT_MONTHLY_USD", "5"))
AGENT_MAX_OUTPUT = min(1500, max(64, int(os.getenv("AGENT_MAX_OUTPUT", "540"))))
AGENT_RATES = os.getenv("AGENT_RATES", {
    "gpt-6-luna": "0.125,0.01,0.5", "gpt-5.4": "2.5,0.25,15", "gpt-4o-mini": "0.15,0.075,0.6",
}.get(AGENT_MODEL, ""))
MEDIA_CONSUME_INPUTS = _env_bool("MEDIA_CONSUME_INPUTS", True)
AGENT_NAME = os.environ.get("AGENT_NAME", "Astra")

# ---------------------------------------------------------------------------
# Media storage / CDN (no hardcoded bucket URLs anywhere else in the code)
# ---------------------------------------------------------------------------
S3_BUCKET_URL = os.environ.get("S3_BUCKET_URL", "")  # host, e.g. s3.us-west-004.backblazeb2.com
S3_BUCKET = os.environ.get("S3_BUCKET", "")
_default_cdn = f"https://{S3_BUCKET_URL}/{S3_BUCKET}" if S3_BUCKET_URL and S3_BUCKET else ""
MEDIA_CDN_BASE = os.environ.get("MEDIA_CDN_BASE", _default_cdn).rstrip("/")

# TMDB metadata enrichment (optional; disabled when unset)
TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "")

# Only used by the manual transcode_hls management command.
HLS_RENDITIONS = os.environ.get("HLS_RENDITIONS", "1080,720,480")

# Existing servers should pin these to their own library identifiers.
CONTENT_HASH_TVSHOWS = os.environ.get("CONTENT_HASH_TVSHOWS", "").strip()
CONTENT_HASH_ANIME = os.environ.get("CONTENT_HASH_ANIME", "").strip()

CSRF_TRUSTED_ORIGINS = _env_list(
    "CSRF_TRUSTED_ORIGINS", "http://localhost:3000 http://localhost:5173"
)

# CORS Configuration
CORS_ALLOW_ALL_ORIGINS = _env_bool("CORS_ALLOW_ALL_ORIGINS", DEBUG)
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = _env_list(
    "CORS_ALLOWED_ORIGINS", "http://localhost:3000 http://localhost:5173"
)

INSTALLED_APPS = [
    "unfold",  # before django.contrib.admin
    "unfold.contrib.filters",  # optional, requires django-filter
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "core",
    "agent",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves collected static files (admin CSS/JS) with DEBUG off in prod.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "core.tv.packaged_viewer",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "api.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "api.wsgi.application"

# Database
# Use SQLite for tests, PostgreSQL for everything else
TESTING = "test" in sys.argv or "pytest" in sys.modules

if TESTING:
    # Use SQLite for tests (no external dependencies)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",  # In-memory database for tests
        }
    }
else:
    # Use PostgreSQL for development and production
    DATABASE_URL = os.environ.get("DATABASE_URL", None)
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=600)}

# Cache key prefix (white-label safe; changing it just cold-starts the cache)
CACHE_KEY_PREFIX = os.environ.get("CACHE_KEY_PREFIX", "nova")

# Caching (Redis) - Disabled during tests
if TESTING:
    # Use dummy cache for tests
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.dummy.DummyCache",
        }
    }
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True
else:
    REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
            },
        }
    }

    # Celery Configuration
    CELERY_BROKER_URL = REDIS_URL
    CELERY_RESULT_BACKEND = REDIS_URL
    CELERY_ACCEPT_CONTENT = ["json"]
    CELERY_TASK_SERIALIZER = "json"
    CELERY_RESULT_SERIALIZER = "json"
    CELERY_TASK_TRACK_STARTED = True
    CELERY_TASK_TIME_LIMIT = 30 * 60  # 30 minutes max per task

# Static files
STATIC_URL = "/static/"
# Overridable so containers running as non-root can point at a writable
# volume (e.g. STATIC_ROOT=/app/tmp/staticfiles).
STATIC_ROOT = Path(os.environ.get("STATIC_ROOT", BASE_DIR / "staticfiles"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# DRF settings with JWT
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        # SessionAuthentication removed to disable CSRF completely
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_PAGINATION_CLASS": "core.pagination.DefaultPagination",
    "PAGE_SIZE": 40,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# JWT Settings
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=365),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# API Documentation
SPECTACULAR_SETTINGS = {
    "TITLE": f"{BRAND_NAME} API",
    "DESCRIPTION": "API for managing movies, TV shows, and anime content",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/",
    "SERVERS": [
        {"url": "http://localhost:8000", "description": "Local Development Server"},
    ],
    "TAGS": [
        {
            "name": "Authentication",
            "description": "Login and token management endpoints",
        },
        {"name": "Movies", "description": "Movie catalog and details"},
        {"name": "TV Shows", "description": "TV shows, seasons, and episodes"},
        {"name": "Anime", "description": "Anime content management"},
        {"name": "Content", "description": "General content categories"},
        {"name": "Genres", "description": "Genre management"},
        {"name": "Tags", "description": "Tags and actors"},
    ],
}

# Django Unfold Configuration
_ADMIN_ICON = BRAND_ICON_URL or "https://img.icons8.com/fluency/48/video.png"
_ADMIN_LOGO = BRAND_LOGO_URL or "https://img.icons8.com/fluency/96/video.png"
UNFOLD = {
    "SITE_TITLE": f"{BRAND_NAME} Admin",
    "SITE_HEADER": f"{BRAND_NAME} Administration",
    "SITE_URL": "/",
    "SITE_ICON": {
        "light": lambda request: _ADMIN_ICON,
        "dark": lambda request: _ADMIN_ICON,
    },
    "SITE_LOGO": {
        "light": lambda request: _ADMIN_LOGO,
        "dark": lambda request: _ADMIN_LOGO,
    },
    "SITE_SYMBOL": "movie",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": True,
    "COLORS": {
        "primary": {
            "50": "239 246 255",
            "100": "219 234 254",
            "200": "191 219 254",
            "300": "147 197 253",
            "400": "96 165 250",
            "500": "59 130 246",
            "600": "37 99 235",
            "700": "29 78 216",
            "800": "30 64 175",
            "900": "30 58 138",
            "950": "23 37 84",
        },
    },
    "EXTENSIONS": {
        "modeltranslation": {
            "flags": {
                "en": "🇬🇧",
                "fr": "🇫🇷",
                "nl": "🇧🇪",
            },
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": "Navigation",
                "separator": True,
                "items": [
                    {
                        "title": "Dashboard",
                        "icon": "dashboard",
                        "link": "/admin/",
                    },
                ],
            },
            {
                "title": "Content Management",
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": "Movies",
                        "icon": "movie",
                        "link": "/admin/core/movie/",
                    },
                    {
                        "title": "Content",
                        "icon": "tv",
                        "link": "/admin/core/content/",
                    },
                    {
                        "title": "Media",
                        "icon": "featured_play_list",
                        "link": "/admin/core/media/",
                    },
                    {
                        "title": "Seasons",
                        "icon": "view_list",
                        "link": "/admin/core/season/",
                    },
                    {
                        "title": "Episodes",
                        "icon": "subscriptions",
                        "link": "/admin/core/episode/",
                    },
                    {
                        "title": "Galleries",
                        "icon": "photo_library",
                        "link": "/admin/core/photocollection/",
                    },
                    {
                        "title": "Photos",
                        "icon": "photo",
                        "link": "/admin/core/photo/",
                    },
                ],
            },
            {
                "title": "Organization",
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": "Genres",
                        "icon": "category",
                        "link": "/admin/core/genre/",
                    },
                    {
                        "title": "Tags (Actors)",
                        "icon": "local_offer",
                        "link": "/admin/core/tag/",
                    },
                    {
                        "title": "Playlists",
                        "icon": "playlist_play",
                        "link": "/admin/core/playlist/",
                    },
                ],
            },
            {
                "title": "User Management",
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": "Users",
                        "icon": "people",
                        "link": "/admin/auth/user/",
                    },
                    {
                        "title": "Groups",
                        "icon": "group",
                        "link": "/admin/auth/group/",
                    },
                    {
                        "title": "Progress",
                        "icon": "trending_up",
                        "link": "/admin/core/progress/",
                    },
                    {
                        "title": "Watchlist",
                        "icon": "bookmark",
                        "link": "/admin/core/watchlist/",
                    },
                ],
            },
            {
                "title": "Advanced",
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": "Subtitles",
                        "icon": "closed_caption",
                        "link": "/admin/core/subtitle/",
                    },
                    {
                        "title": "Watch Parties",
                        "icon": "group_work",
                        "link": "/admin/core/watchparty/",
                    },
                ],
            },
            {
                "title": "AI & Automation",
                "separator": True,
                "collapsible": True,
                "items": [
                    {
                        "title": "Conversations",
                        "icon": "smart_toy",
                        "link": "/admin/agent/conversation/",
                    },
                    {
                        "title": "Messages",
                        "icon": "chat",
                        "link": "/admin/agent/message/",
                    },
                    {
                        "title": "Realtime Subtitles",
                        "icon": "subtitles",
                        "link": "/admin/core/subtitlerealtime/",
                    },
                ],
            },
        ],
    },
}

# Frontend URL
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")
