from django.urls import path

from . import views

urlpatterns = [
    path("chat/", views.chat, name="agent_chat"),
    path("chat/stream/", views.chat_stream, name="agent_chat_stream"),
    path(
        "player-context/heartbeat/",
        views.player_context_heartbeat,
        name="agent_player_context_heartbeat",
    ),
    path("history/", views.conversation_history, name="agent_history"),
    path(
        "history/<str:conversation_id>/",
        views.conversation_history,
        name="agent_history_detail",
    ),
]
