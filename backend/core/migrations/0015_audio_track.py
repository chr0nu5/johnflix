# Generated manually for audio sidecar support.

import shared.helper
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0014_ai_subtitle_track"),
    ]

    operations = [
        migrations.CreateModel(
            name="AudioTrack",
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
                ("language", models.CharField(default="und", max_length=10)),
                ("label", models.CharField(max_length=255)),
                (
                    "audio",
                    models.FileField(
                        max_length=500,
                        upload_to=shared.helper.Helper.get_file_path,
                    ),
                ),
                (
                    "time_offset",
                    models.FloatField(blank=True, default=0.0, null=True),
                ),
                (
                    "created_date",
                    models.DateTimeField(auto_now_add=True, blank=True, null=True),
                ),
                (
                    "modified_date",
                    models.DateTimeField(auto_now=True, blank=True, null=True),
                ),
            ],
            options={
                "ordering": ["language", "label"],
                "indexes": [
                    models.Index(fields=["language"], name="core_audiot_language_idx"),
                ],
            },
        ),
        migrations.AddField(
            model_name="episode",
            name="audio_tracks",
            field=models.ManyToManyField(
                blank=True, related_name="episodes", to="core.audiotrack"
            ),
        ),
        migrations.AddField(
            model_name="movie",
            name="audio_tracks",
            field=models.ManyToManyField(
                blank=True, related_name="movies", to="core.audiotrack"
            ),
        ),
    ]
