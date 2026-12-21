from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import Content

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    """Serializer for user profile information"""

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "is_staff",
            "is_superuser",
        ]


class ContentMenuSerializer(serializers.ModelSerializer):
    """Serializer for content items in navigation menu"""

    class Meta:
        model = Content
        fields = ["hash", "name"]
        read_only_fields = ["hash", "name"]
        read_only_fields = fields
