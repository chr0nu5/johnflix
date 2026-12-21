from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("agent", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PlayerContext",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("session_id", models.CharField(blank=True, max_length=64, null=True)),
                ("current_page", models.CharField(blank=True, default="", max_length=255)),
                (
                    "current_media_hash",
                    models.CharField(blank=True, max_length=36, null=True),
                ),
                ("media_type", models.CharField(blank=True, default="", max_length=16)),
                ("is_playing", models.BooleanField(default=False)),
                ("current_time", models.FloatField(default=0)),
                ("duration", models.FloatField(default=0)),
                ("progress_pct", models.FloatField(default=0)),
                ("playback_rate", models.FloatField(default=1)),
                ("volume", models.FloatField(default=1)),
                ("context_data", models.JSONField(blank=True, default=dict)),
                ("created_date", models.DateTimeField(auto_now_add=True)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="player_context",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-updated_date"]},
        ),
    ]
