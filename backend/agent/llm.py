"""
LLM client configuration for the agent app.

The agent talks to any OpenAI-compatible API. All connection details come
from Django settings (never hardcoded):

- ``AGENT_API_KEY``  — API key; empty means the agent is disabled and the
  chat endpoints answer 503 {"error": "Agent is not configured"}.
- ``AGENT_BASE_URL`` — API base URL (default https://api.openai.com/v1).
- ``AGENT_MODEL``    — model name used for every completion call.
"""

from django.conf import settings
from openai import OpenAI


def agent_enabled() -> bool:
    """Whether the agent is configured (an API key is present)."""
    return bool(settings.AGENT_RATES and (settings.AGENT_API_KEY or settings.AGENT_DEV_SSH))


def get_agent_client() -> OpenAI:
    """Build an OpenAI-compatible client from settings."""
    if settings.AGENT_DEV_SSH:
        from .bridge import relay
        return OpenAI(api_key="ssh-transport", base_url="https://api.openai.com/v1", max_retries=0,
                      http_client=relay(settings.AGENT_DEV_SSH))
    return OpenAI(
        max_retries=0, timeout=38, api_key=settings.AGENT_API_KEY,
        base_url=settings.AGENT_BASE_URL,
    )


def get_agent_model() -> str:
    """Model name for agent completions (never hardcode a model)."""
    return settings.AGENT_MODEL
