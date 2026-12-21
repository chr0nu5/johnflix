import os

from celery import Celery

# Set default Django settings
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "api.settings")

# Create Celery app (name is white-label configurable)
app = Celery(os.getenv("CELERY_APP_NAME", "nova"))

# Load config from Django settings with 'CELERY_' prefix
app.config_from_object("django.conf:settings", namespace="CELERY")

# Auto-discover tasks in all installed apps
app.autodiscover_tasks()


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_int_or_none(name: str, default: int | None = None) -> int | None:
    value = os.getenv(name)
    if value is None or str(value).strip() == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# Runtime reliability for transient Redis/network interruptions.
app.conf.broker_connection_retry_on_startup = _env_bool(
    "CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP",
    True,
)
app.conf.broker_connection_retry = _env_bool(
    "CELERY_BROKER_CONNECTION_RETRY",
    True,
)
app.conf.broker_connection_max_retries = _env_int_or_none(
    "CELERY_BROKER_CONNECTION_MAX_RETRIES",
    None,
)
app.conf.worker_cancel_long_running_tasks_on_connection_loss = _env_bool(
    "CELERY_WORKER_CANCEL_TASKS_ON_CONNECTION_LOSS",
    True,
)

broker_transport_options = dict(app.conf.get("broker_transport_options", {}) or {})
broker_transport_options.update(
    {
        "health_check_interval": _env_int("CELERY_REDIS_HEALTH_CHECK_INTERVAL", 30),
        "retry_on_timeout": _env_bool("CELERY_REDIS_RETRY_ON_TIMEOUT", True),
        "socket_keepalive": _env_bool("CELERY_REDIS_SOCKET_KEEPALIVE", True),
    }
)
app.conf.broker_transport_options = broker_transport_options

result_backend_transport_options = dict(
    app.conf.get("result_backend_transport_options", {}) or {}
)
result_backend_transport_options.update(
    {
        "health_check_interval": _env_int("CELERY_REDIS_HEALTH_CHECK_INTERVAL", 30),
        "retry_on_timeout": _env_bool("CELERY_REDIS_RETRY_ON_TIMEOUT", True),
        "socket_keepalive": _env_bool("CELERY_REDIS_SOCKET_KEEPALIVE", True),
    }
)
app.conf.result_backend_transport_options = result_backend_transport_options
app.conf.task_routes = {
    "core.tasks.generate_ai_subtitle_track": {"queue": "subtitles_ai"},
    "core.tasks.generate_realtime_subtitle": {"queue": "subtitles_ai"},
    "core.tasks.monitor_ai_subtitle_tracks_task": {"queue": "subtitles_ai"},
}
app.conf.beat_schedule_filename = os.getenv(
    "CELERY_BEAT_SCHEDULE_FILENAME",
    "/app/tmp/celerybeat-schedule",
)


def _disable_consumer_bootstep(step_path: str) -> None:
    """
    Remove a Celery consumer bootstep globally.

    This is a defensive fallback when runtime/entrypoint flags are not
    guaranteed to be applied in every deployment environment.
    """
    try:
        from celery.worker.consumer.consumer import Consumer
    except Exception:
        return

    steps = list(getattr(Consumer.Blueprint, "default_steps", []) or [])
    if step_path in steps:
        Consumer.Blueprint.default_steps = [s for s in steps if s != step_path]


if _env_bool("CELERY_FORCE_DISABLE_MINGLE", True):
    _disable_consumer_bootstep("celery.worker.consumer.mingle:Mingle")

if _env_bool("CELERY_FORCE_DISABLE_GOSSIP", False):
    _disable_consumer_bootstep("celery.worker.consumer.gossip:Gossip")

if _env_bool("CELERY_FORCE_DISABLE_HEARTBEAT", False):
    _disable_consumer_bootstep("celery.worker.consumer.heart:Heart")


# Configure beat schedule (all intervals tunable via env vars).
beat_schedule = {
    "enrich-movies-metadata": {
        "task": "core.tasks.enrich_movies_metadata",
        "schedule": _env_float("CELERY_ENRICH_MOVIES_INTERVAL_SECONDS", 60.0),
    },
    "enrich-series-metadata": {
        "task": "core.tasks.enrich_series_metadata",
        "schedule": _env_float("CELERY_ENRICH_SERIES_INTERVAL_SECONDS", 60.0),
    },
}

if _env_bool("MEDIA_PIPELINE_AUTOSCAN_ENABLED", False):
    beat_schedule["scan-media-uploads"] = {
        "task": "core.tasks.scan_media_uploads_task",
        "schedule": _env_float("MEDIA_PIPELINE_AUTOSCAN_INTERVAL_SECONDS", 30.0),
    }

if _env_bool("AI_SUBTITLE_HEALTH_MONITOR_ENABLED", True):
    beat_schedule["monitor-ai-subtitle-tracks"] = {
        "task": "core.tasks.monitor_ai_subtitle_tracks_task",
        "schedule": _env_float("AI_SUBTITLE_HEALTH_MONITOR_INTERVAL_SECONDS", 120.0),
    }

app.conf.beat_schedule = beat_schedule


@app.task(bind=True)
def debug_task(self):
    print(f"Request: {self.request!r}")
