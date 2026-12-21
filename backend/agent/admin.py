from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Conversation, Message


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    fields = ("role", "content", "created_date")
    readonly_fields = ("role", "content", "created_date")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Conversation)
class ConversationAdmin(ModelAdmin):
    list_display = ("hash", "user", "title", "message_count", "created_date")
    list_filter = ("created_date", "user")
    search_fields = ("hash", "user__username", "title")
    readonly_fields = ("hash", "created_date", "modified_date")
    inlines = [MessageInline]

    fieldsets = (
        ("Basic Information", {"fields": ("hash", "user", "title")}),
        (
            "Metadata",
            {"fields": ("created_date", "modified_date"), "classes": ("collapse",)},
        ),
    )

    def message_count(self, obj):
        return obj.messages.count()

    message_count.short_description = "Messages"


@admin.register(Message)
class MessageAdmin(ModelAdmin):
    list_display = ("id", "conversation", "role", "content_preview", "created_date")
    list_filter = ("role", "created_date")
    search_fields = ("content", "conversation__hash", "conversation__user__username")
    readonly_fields = ("created_date",)

    fieldsets = (
        ("Message", {"fields": ("conversation", "role", "content")}),
        ("Metadata", {"fields": ("created_date",), "classes": ("collapse",)}),
    )

    def content_preview(self, obj):
        return obj.content[:100] + ("..." if len(obj.content) > 100 else "")

    content_preview.short_description = "Content"
