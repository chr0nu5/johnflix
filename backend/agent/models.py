import uuid

from django.contrib.auth.models import User
from django.db import models


class Conversation(models.Model):
    """Stores conversation history between user and agent"""

    hash = models.CharField(max_length=36, unique=True, db_index=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    title = models.CharField(max_length=255, blank=True, null=True)
    created_date = models.DateTimeField(auto_now_add=True)
    modified_date = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.hash:
            self.hash = str(uuid.uuid4())
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.username} - {self.title or self.hash}"

    class Meta:
        ordering = ["-created_date"]


class Message(models.Model):
    """Individual messages in a conversation"""

    ROLE_CHOICES = (
        ("user", "User"),
        ("assistant", "Assistant"),
        ("system", "System"),
    )

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    content = models.TextField()
    created_date = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.role}: {self.content[:50]}..."

    class Meta:
        ordering = ["created_date"]


class PlayerContext(models.Model):
    """Latest known player context for each user (for context-aware agent chats)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="player_context")
    session_id = models.CharField(max_length=64, blank=True, null=True)
    current_page = models.CharField(max_length=255, blank=True, default="")
    current_media_hash = models.CharField(max_length=36, blank=True, null=True)
    media_type = models.CharField(max_length=16, blank=True, default="")
    is_playing = models.BooleanField(default=False)
    current_time = models.FloatField(default=0)
    duration = models.FloatField(default=0)
    progress_pct = models.FloatField(default=0)
    playback_rate = models.FloatField(default=1)
    volume = models.FloatField(default=1)
    context_data = models.JSONField(default=dict, blank=True)
    created_date = models.DateTimeField(auto_now_add=True)
    updated_date = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_date"]

    def __str__(self):
        media = self.current_media_hash or "no-media"
        return f"{self.user.username} - {media} ({self.updated_date})"


class MonthlyUsage(models.Model):
    """Installation-wide ledger in microdollars. No prompts or user identifiers."""

    month = models.CharField(max_length=7, primary_key=True)
    reserved = models.PositiveBigIntegerField(default=0)
    charged = models.PositiveBigIntegerField(default=0)
    requests = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveBigIntegerField(default=0)
    output_tokens = models.PositiveBigIntegerField(default=0)
