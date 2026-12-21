"""
Agent endpoints: chat (JSON), chat stream (SSE), player heartbeat and
conversation history.

The legacy POST /agent/chat/ contract is byte-compatible:
    200 -> {"conversation_id", "message"[, "navigate_to"]}
    400 -> {"error": "Message is required"}
    404 -> {"error": "Conversation not found"}
    500 -> {"error": "Failed to get response from agent: <exc>"}
    503 -> {"error": "Agent is not configured"} (no AGENT_API_KEY)

Tool implementations live in agent.tools; LLM client config in agent.llm.
"""

import json
from pathlib import Path

from django.conf import settings
from django.http import StreamingHttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from django.db.models import Q
from core.models import Episode, Progress, WatchList
from core.visibility import filter_visible, resolve_hidden_mode
from .budget import complete, BudgetExceeded

from .llm import agent_enabled, get_agent_client, get_agent_model
from .models import Conversation, Message, PlayerContext
from .tools import (
    TOOLS,
    _sanitize_agent_response_text,
    execute_tool,
    get_active_media_context,
)

AGENT_DISABLED_ERROR = {"error": "Agent is not configured"}

# Keywords that force tool usage on the first LLM round (legacy heuristic).
NAVIGATION_KEYWORDS = [
    "show me",
    "recommend",
    "want to watch",
    "play",
    "open",
    "take me",
    "browse",
    "see",
    "watch",
    "find",
    "search for",
    "looking for",
    "action",
    "comedy",
    "horror",
    "thriller",
    "drama",
    "movies",
    "shows",
]

# Search tools whose first result triggers auto-navigation.
AUTO_NAVIGATE_SEARCH_TOOLS = {
    "advanced_search",
    "search_movies",
    "fuzzy_search_movies",
    "fuzzy_search_catalog",
    "search_shows",
    "search_series",
}

# Tools that return a single object and navigate straight to it.
AUTO_NAVIGATE_SINGLE_TOOLS = {"surprise_me"}


def get_system_prompt():
    """Load system prompt template and apply agent/brand names."""
    prompt_path = Path(__file__).parent / "system_prompt.txt"
    with open(prompt_path, "r") as f:
        template = f.read()
    return template.replace("{agent_name}", settings.AGENT_NAME).replace(
        "{brand_name}", settings.BRAND_NAME
    )


def get_user_context(user):
    """Build user context with watchlist and progress"""
    context = {
        "first_name": user.first_name or user.username,
        "is_superuser": bool(user.is_superuser),
        "watchlist": [],
        "in_progress": [],
    }

    public = Q(movie__hidden=False) | Q(
        movie__isnull=True, episode__in=filter_visible(Episode.objects.all(), hidden_mode=False)
    )
    # Get watchlist
    watchlist_items = WatchList.objects.filter(public, user=user).select_related(
        "movie", "episode__season__media"
    )[:20]
    for item in watchlist_items:
        if item.movie:
            context["watchlist"].append(item.movie.title)
        elif item.episode:
            show_name = (
                item.episode.season.media.name
                if item.episode.season and item.episode.season.media
                else "Unknown"
            )
            context["watchlist"].append(
                f"{show_name} - S{item.episode.season.number}E{item.episode.number}: {item.episode.title}"
            )

    # Get progress
    progress_items = Progress.objects.filter(public, user=user).select_related(
        "movie", "episode__season__media"
    )[:10]
    for item in progress_items:
        if item.movie and item.movie.duration:
            percentage = int((item.time / item.movie.duration) * 100)
            context["in_progress"].append(
                {"title": item.movie.title, "progress": f"{percentage}%"}
            )
        elif item.episode and item.episode.duration:
            percentage = int((item.time / item.episode.duration) * 100)
            show_name = (
                item.episode.season.media.name
                if item.episode.season and item.episode.season.media
                else "Unknown"
            )
            context["in_progress"].append(
                {
                    "title": f"{show_name} - S{item.episode.season.number}E{item.episode.number}",
                    "progress": f"{percentage}%",
                }
            )

    return context


def _resolve_player_fallback(user, current_page, current_media_hash):
    """
    Fill missing page/media context from the latest heartbeat (fresh <= 900s).
    Returns (player_context, current_page, current_media_hash).
    """
    player_context = None
    try:
        player_context = user.player_context
        is_fresh_context = (
            timezone.now() - player_context.updated_date
        ).total_seconds() <= 900
        if is_fresh_context:
            current_page = current_page or player_context.current_page
            current_media_hash = (
                current_media_hash or player_context.current_media_hash
            )
    except PlayerContext.DoesNotExist:
        player_context = None
    return player_context, current_page, current_media_hash


def _get_or_create_conversation(user, conversation_id):
    """
    Resolve the conversation for a chat turn.
    Priority: explicit conversation_id > most recent conversation > new one.
    Returns (conversation, error_response).
    """
    if conversation_id:
        try:
            return Conversation.objects.get(hash=conversation_id, user=user), None
        except Conversation.DoesNotExist:
            return None, Response(
                {"error": "Conversation not found"}, status=status.HTTP_404_NOT_FOUND
            )
    conversation = (
        Conversation.objects.filter(user=user).order_by("-modified_date").first()
    )
    if not conversation:
        conversation = Conversation.objects.create(user=user)
    return conversation, None


def _build_system_message(user, current_page, current_media_hash, player_context):
    """System prompt + user context + player state + active media context."""
    user_context = get_user_context(user)
    system_message = get_system_prompt()
    system_message += "\n\n## Current User Context:\n"

    # Add current page context
    if current_page:
        if current_page.startswith("/player/"):
            system_message += "- Currently watching: User is in the player context\n"
        else:
            system_message += f"- Current page: {current_page}\n"

    if player_context:
        system_message += "\n## Latest Player State:\n"
        system_message += f"- Playing: {player_context.is_playing}\n"
        system_message += (
            f"- Timestamp: {int(player_context.current_time)}s / {int(player_context.duration)}s\n"
        )
        system_message += f"- Progress: {round(player_context.progress_pct, 1)}%\n"
        system_message += f"- Speed: {player_context.playback_rate}x\n"

    # Add current movie/episode info if available
    if current_media_hash:
        media_context = get_active_media_context(current_media_hash)
        if media_context:
            if media_context["type"] == "movie":
                system_message += "\n## Currently Playing Movie:\n"
                system_message += f"- Title: {media_context['title']}\n"
                if media_context.get("year"):
                    system_message += f"- Year: {media_context['year']}\n"
                if media_context.get("duration"):
                    system_message += (
                        f"- Duration: {int(media_context['duration'] // 60)} minutes\n"
                    )
                if media_context.get("genres"):
                    system_message += (
                        f"- Genres: {', '.join(media_context['genres'][:5])}\n"
                    )
                if media_context.get("cast_and_crew"):
                    system_message += (
                        f"- Cast: {', '.join(media_context['cast_and_crew'][:5])}\n"
                    )
                if media_context.get("description"):
                    desc = media_context["description"]
                    system_message += (
                        f"- Description: {(desc[:200] + '...') if len(desc) > 200 else desc}\n"
                    )
            else:
                system_message += "\n## Currently Playing Episode:\n"
                system_message += f"- Show: {media_context.get('series_title')}\n"
                system_message += (
                    f"- Episode: S{media_context.get('season')}E{media_context.get('episode')} - {media_context.get('title')}\n"
                )
                if media_context.get("duration"):
                    system_message += (
                        f"- Duration: {int(media_context['duration'] // 60)} minutes\n"
                    )
                if media_context.get("genres"):
                    system_message += (
                        f"- Genres: {', '.join(media_context['genres'][:5])}\n"
                    )
                if media_context.get("description"):
                    desc = media_context["description"]
                    system_message += (
                        f"- Description: {(desc[:200] + '...') if len(desc) > 200 else desc}\n"
                    )
            system_message += (
                "\nWhen user asks about 'this movie', 'this film', 'this episode', or "
                "'what I'm watching', refer to the active media above.\n"
            )

    if user_context["watchlist"]:
        system_message += f"- Watchlist ({len(user_context['watchlist'])} items): {', '.join(user_context['watchlist'][:5])}"
        if len(user_context["watchlist"]) > 5:
            system_message += f" and {len(user_context['watchlist']) - 5} more"
        system_message += "\n"

    if user_context["in_progress"]:
        system_message += "- Currently watching: "
        progress_list = [
            f"{item['title']} ({item['progress']})"
            for item in user_context["in_progress"][:3]
        ]
        system_message += ", ".join(progress_list)
        system_message += "\n"

    return system_message


def _build_chat_messages(conversation, system_message, message_text):
    """System message + last 10 history messages + current user message."""
    messages = [{"role": "system", "content": system_message}]

    # Last 10 messages excluding the current one we just saved, chronological.
    history = conversation.messages.exclude(role="system").order_by("-created_date")[
        1:11
    ]
    for msg in reversed(list(history)):
        messages.append({"role": msg.role, "content": msg.content[:1200]})

    messages.append({"role": "user", "content": message_text})
    return messages


def active_tools(text, media):
    """Expose the small search set by default. Keep broader tools for the relevant intent."""
    import re
    names = {"advanced_search", "fuzzy_search_catalog", "find_by_person", "navigate_to", "mood_recommendation"}
    if media:
        names.add("get_current_movie_info")
    for pattern, options in (
        (r"playlist|cria|create", ["create_playlist"]),
        (r"compar|versus| vs |diferen", ["compare_movies"]),
        (r"estat|assist|watche|hist|progres|tempo|quant|how (much|many)|coverage", ["get_coverage_stats", "get_watch_stats", "get_series_progress"]),
        (r"list|salv|saved|pendente", ["smart_watchlist"]),
        (r"série|serie|show|epis|temporada|season", ["search_series", "search_shows", "get_series_progress"]),
        (r"surpr|sorte|random|descobr|explor|hidden|joia|gem|esquecid|recom|sug|indic", ["surprise_me", "get_hidden_gems", "get_explore_deck"]),
        (r"genre|gêner|gener|tags?", ["search_genres", "search_tags"]),
        (r"filme|movie|film", ["fuzzy_search_movies"]),
    ):
        if re.search(pattern, text, re.IGNORECASE):
            names.update(options)
    return [tool for tool in TOOLS if tool["function"]["name"] in names]


def _should_force_tools(message_text):
    """Detect if user wants to navigate (force tool usage)."""
    lowered = message_text.lower()
    return any(keyword in lowered for keyword in NAVIGATION_KEYWORDS)


def _resolve_auto_navigation(function_name, result, navigate_to):
    """
    Auto-navigation rules (identical to the legacy chat endpoint):
    - create_playlist result with "url"
    - get_series_progress with next_episode.url
    - navigate_to tool ({"path": ...} or plain string)
    - search tools: first result's "url"
    Last processed tool wins.
    """
    if function_name == "create_playlist":
        if isinstance(result, dict) and "url" in result:
            navigate_to = result["url"]

    if function_name == "get_series_progress":
        if (
            isinstance(result, dict)
            and "next_episode" in result
            and result["next_episode"]
        ):
            if "url" in result["next_episode"]:
                navigate_to = result["next_episode"]["url"]

    if function_name == "navigate_to" and result:
        if isinstance(result, dict) and "path" in result:
            navigate_to = result["path"]
        elif isinstance(result, str):
            navigate_to = result

    if function_name in AUTO_NAVIGATE_SEARCH_TOOLS:
        if isinstance(result, list) and result:
            first_result = result[0]
            if isinstance(first_result, dict) and first_result.get("url"):
                navigate_to = first_result["url"]

    if function_name in AUTO_NAVIGATE_SINGLE_TOOLS:
        if isinstance(result, dict) and result.get("url"):
            navigate_to = result["url"]

    return navigate_to


def _run_tool_call(tool_call, request, current_media_hash, navigate_to):
    """Execute one tool call; returns (name, tool_message, navigate_to)."""
    function_name = tool_call.function.name
    function_args = json.loads(tool_call.function.arguments)
    function_args.pop("hidden", None)

    result = execute_tool(
        function_name,
        function_args,
        request.user,
        current_movie_hash=current_media_hash,
        request=request,
    )
    navigate_to = _resolve_auto_navigation(function_name, result, navigate_to)

    tool_message = {
        "tool_call_id": tool_call.id,
        "role": "tool",
        "name": function_name,
        "content": json.dumps(result, ensure_ascii=False, separators=(",", ":"))[:6500],
    }
    return function_name, tool_message, navigate_to


def _assistant_tool_calls_message(assistant_message):
    """Serialize the assistant message that requested tool calls."""
    return {
        "role": "assistant",
        "content": assistant_message.content,
        "tool_calls": [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in assistant_message.tool_calls
        ],
    }


def _persist_assistant_response(conversation, message_text, response_text):
    """Save assistant message and set conversation title on first exchange."""
    Message.objects.create(
        conversation=conversation, role="assistant", content=response_text
    )
    if not conversation.title and conversation.messages.count() <= 2:
        title = message_text[:50] + ("..." if len(message_text) > 50 else "")
        conversation.title = title
        conversation.save()


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def player_context_heartbeat(request):
    """
    Persist latest player state so the agent can reason with full playback context.
    """
    user = request.user
    payload = request.data or {}

    current_time = float(payload.get("current_time") or 0)
    duration = float(payload.get("duration") or 0)
    progress_pct = (current_time / duration * 100) if duration > 0 else 0

    defaults = {
        "session_id": payload.get("session_id"),
        "current_page": payload.get("current_page", ""),
        "current_media_hash": payload.get("current_media_hash"),
        "media_type": payload.get("media_type", ""),
        "is_playing": bool(payload.get("is_playing", False)),
        "current_time": current_time,
        "duration": duration,
        "progress_pct": progress_pct,
        "playback_rate": float(payload.get("playback_rate") or 1),
        "volume": float(payload.get("volume") or 1),
        "context_data": payload.get("context_data") or {},
    }

    context, _ = PlayerContext.objects.update_or_create(user=user, defaults=defaults)

    return Response(
        {
            "status": "ok",
            "updated_date": context.updated_date,
            "progress_pct": round(context.progress_pct, 2),
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def chat(request):
    """
    Main chat endpoint for the AI agent

    POST /api/agent/chat/
    {
        "message": "Can you recommend a good action movie?",
        "conversation_id": "optional-conversation-hash",
        "current_media_hash": "optional-movie-hash-if-in-player"
    }
    """
    if not agent_enabled():
        return Response(
            AGENT_DISABLED_ERROR, status=status.HTTP_503_SERVICE_UNAVAILABLE
        )

    user = request.user
    message_text = request.data.get("message", "")
    if resolve_hidden_mode(request):
        return Response(status=404)
    if not isinstance(message_text, str) or len(message_text) > 1800:
        return Response({"error": "Invalid message length"}, status=400)
    message_text = message_text.strip()
    conversation_id = request.data.get("conversation_id")
    current_page = request.data.get("current_page", "")
    current_media_hash = request.data.get("current_media_hash")

    # Fallback to latest heartbeat context when frontend does not pass full context.
    player_context, current_page, current_media_hash = _resolve_player_fallback(
        user, current_page, current_media_hash
    )

    if not message_text:
        return Response(
            {"error": "Message is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    conversation, error_response = _get_or_create_conversation(user, conversation_id)
    if error_response:
        return error_response

    # Save user message
    Message.objects.create(conversation=conversation, role="user", content=message_text)

    system_message = _build_system_message(
        user, current_page, current_media_hash, player_context
    )
    messages = _build_chat_messages(conversation, system_message, message_text)

    try:
        force_tools = _should_force_tools(message_text)

        client = get_agent_client()
        model = get_agent_model()
        response = complete(client,
                            model=model,
                            messages=messages,
                            tools=active_tools(message_text, current_media_hash),
                            tool_choice="required" if force_tools else "auto",
                            )

        assistant_message = response.choices[0].message
        navigate_to = None

        if assistant_message.tool_calls:
            tool_results = []
            for tool_call in assistant_message.tool_calls:
                _, tool_message, navigate_to = _run_tool_call(
                    tool_call, request, current_media_hash, navigate_to
                )
                tool_results.append(tool_message)

            # Add tool results to messages and get final response
            messages.append(_assistant_tool_calls_message(assistant_message))
            messages.extend(tool_results)

            final_response = complete(client,
                                      model=model,
                                      messages=messages,
                                      )
            response_text = final_response.choices[0].message.content
        else:
            response_text = assistant_message.content

        # Do not leak markdown/raw URLs to users; frontend navigation uses navigate_to.
        response_text = _sanitize_agent_response_text(
            response_text, navigate_to=navigate_to
        )

        _persist_assistant_response(conversation, message_text, response_text)

        response_data = {
            "conversation_id": conversation.hash,
            "message": response_text,
        }
        if navigate_to:
            response_data["navigate_to"] = navigate_to

        return Response(response_data, status=status.HTTP_200_OK)

    except BudgetExceeded:
        return Response({"error": "monthly_budget"}, status=429)
    except Exception:
        return Response(
            {"error": "Failed to get response from agent"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


def _sse_event(event_type, payload):
    """Format one server-sent event."""
    return f"event: {event_type}\ndata: {json.dumps(payload)}\n\n"


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def chat_stream(request):
    """
    Streaming chat endpoint (SSE).

    POST /api/agent/chat/stream/ — same request body as /agent/chat/.

    Events (in order):
    - tool_call {"name": ...}    one per executed tool
    - navigate  {"path": ...}    as soon as auto-navigation is decided
    - token     {"text": ...}    content deltas of the final completion
    - done      {"conversation_id", "message"[, "navigate_to"]}
    - error     {"error": ...}   on mid-stream failure

    Persistence and sanitization are identical to the legacy /agent/chat/;
    the [ENABLE_AI_SUBTITLES(:lang)] marker is preserved in "message".
    """
    if not agent_enabled():
        return Response(
            AGENT_DISABLED_ERROR, status=status.HTTP_503_SERVICE_UNAVAILABLE
        )

    user = request.user
    message_text = request.data.get("message", "")
    if resolve_hidden_mode(request):
        return Response(status=404)
    if not isinstance(message_text, str) or len(message_text) > 1800:
        return Response({"error": "Invalid message length"}, status=400)
    message_text = message_text.strip()
    conversation_id = request.data.get("conversation_id")
    current_page = request.data.get("current_page", "")
    current_media_hash = request.data.get("current_media_hash")

    player_context, current_page, current_media_hash = _resolve_player_fallback(
        user, current_page, current_media_hash
    )

    if not message_text:
        return Response(
            {"error": "Message is required"}, status=status.HTTP_400_BAD_REQUEST
        )

    conversation, error_response = _get_or_create_conversation(user, conversation_id)
    if error_response:
        return error_response

    # Save user message before calling the LLM (same as legacy chat).
    Message.objects.create(conversation=conversation, role="user", content=message_text)

    system_message = _build_system_message(
        user, current_page, current_media_hash, player_context
    )
    messages = _build_chat_messages(conversation, system_message, message_text)
    force_tools = _should_force_tools(message_text)

    def event_stream():
        navigate_to = None
        try:
            client = get_agent_client()
            model = get_agent_model()

            # First round is non-streaming so tool calls can be dispatched.
            response = complete(client,
                                model=model,
                                messages=messages,
                                tools=active_tools(message_text, current_media_hash),
                                tool_choice="required" if force_tools else "auto",
                                )
            assistant_message = response.choices[0].message

            if assistant_message.tool_calls:
                tool_results = []
                for tool_call in assistant_message.tool_calls:
                    yield _sse_event("tool_call", {"name": tool_call.function.name})
                    previous_navigate = navigate_to
                    _, tool_message, navigate_to = _run_tool_call(
                        tool_call, request, current_media_hash, navigate_to
                    )
                    tool_results.append(tool_message)
                    if navigate_to and navigate_to != previous_navigate:
                        yield _sse_event("navigate", {"path": navigate_to})

                messages.append(_assistant_tool_calls_message(assistant_message))
                messages.extend(tool_results)

                # Final round streamed token by token.
                stream = complete(client,
                                  model=model,
                                  messages=messages,
                                  stream=True,
                                  )
                collected = []
                for chunk in stream:
                    if not getattr(chunk, "choices", None):
                        continue
                    delta = chunk.choices[0].delta
                    text = getattr(delta, "content", None) if delta else None
                    if text:
                        collected.append(text)
                        yield _sse_event("token", {"text": text})
                response_text = "".join(collected)
            else:
                response_text = assistant_message.content or ""
                if response_text:
                    yield _sse_event("token", {"text": response_text})

            # Same sanitization as the legacy endpoint; it never strips the
            # [ENABLE_AI_SUBTITLES(:lang)] marker.
            response_text = _sanitize_agent_response_text(
                response_text, navigate_to=navigate_to
            )

            _persist_assistant_response(conversation, message_text, response_text)

            done_payload = {
                "conversation_id": conversation.hash,
                "message": response_text,
            }
            if navigate_to:
                done_payload["navigate_to"] = navigate_to
            yield _sse_event("done", done_payload)
        except BudgetExceeded:
            yield _sse_event("error", {"error": "monthly_budget"})
        except Exception:
            yield _sse_event(
                "error", {"error": "Failed to get response from agent"}
            )

    response = StreamingHttpResponse(
        event_stream(), content_type="text/event-stream"
    )
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def conversation_history(request, conversation_id=None):
    """
    Get conversation history

    GET /api/agent/history/ - List all conversations
    GET /api/agent/history/<conversation_id>/ - Get specific conversation
    """
    user = request.user

    if conversation_id:
        try:
            conversation = Conversation.objects.get(hash=conversation_id, user=user)
            messages = conversation.messages.exclude(role="system")

            return Response(
                {
                    "conversation_id": conversation.hash,
                    "title": conversation.title,
                    "created_date": conversation.created_date,
                    "messages": [
                        {
                            "role": msg.role,
                            "content": msg.content,
                            "created_date": msg.created_date,
                        }
                        for msg in messages
                    ],
                }
            )
        except Conversation.DoesNotExist:
            return Response(
                {"error": "Conversation not found"}, status=status.HTTP_404_NOT_FOUND
            )
    else:
        conversations = Conversation.objects.filter(user=user)[:20]
        return Response(
            {
                "conversations": [
                    {
                        "conversation_id": conv.hash,
                        "title": conv.title,
                        "created_date": conv.created_date,
                        "message_count": conv.messages.count(),
                    }
                    for conv in conversations
                ]
            }
        )
