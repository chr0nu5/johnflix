from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0011_media_backdrop_media_bypass_metadata_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddIndex(
            model_name="movie",
            index=models.Index(
                fields=["hidden", "-created_date"],
                name="core_movie_hid_created_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="movie",
            index=models.Index(
                fields=["hidden", "-views"],
                name="core_movie_hid_views_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="movie",
            index=models.Index(fields=["-date"], name="core_movie_date_desc_idx"),
        ),
        migrations.AddIndex(
            model_name="progress",
            index=models.Index(
                fields=["user", "-modified_date"],
                name="core_prog_user_mod_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="progress",
            index=models.Index(
                fields=["user", "movie", "-modified_date"],
                name="core_prog_user_movie_mod_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="progress",
            index=models.Index(
                fields=["user", "episode", "-modified_date"],
                name="core_prog_user_episode_mod_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="watchlist",
            index=models.Index(
                fields=["user", "-created_date"],
                name="core_watch_user_created_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="watchlist",
            index=models.Index(
                fields=["user", "movie"],
                name="core_watch_user_movie_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="watchlist",
            index=models.Index(
                fields=["user", "episode"],
                name="core_watch_user_episode_idx",
            ),
        ),
        migrations.CreateModel(
            name="UserInteractionSignal",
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
                (
                    "signal_type",
                    models.CharField(
                        choices=[
                            ("play_start", "Play Start"),
                            ("watch_progress", "Watch Progress"),
                            ("watch_completed", "Watch Completed"),
                            ("watchlist_add", "Watchlist Add"),
                            ("watchlist_remove", "Watchlist Remove"),
                            ("recommendation_click", "Recommendation Click"),
                        ],
                        max_length=32,
                    ),
                ),
                ("signal_value", models.FloatField(default=1.0)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("created_date", models.DateTimeField(auto_now_add=True)),
                (
                    "episode",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        to="core.episode",
                    ),
                ),
                (
                    "media",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        to="core.media",
                    ),
                ),
                (
                    "movie",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        to="core.movie",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_date"],
            },
        ),
        migrations.AddIndex(
            model_name="userinteractionsignal",
            index=models.Index(
                fields=["user", "signal_type", "-created_date"],
                name="core_sig_user_type_mod_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="userinteractionsignal",
            index=models.Index(
                fields=["user", "-created_date"],
                name="core_sig_user_created_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="userinteractionsignal",
            index=models.Index(
                fields=["movie", "signal_type", "-created_date"],
                name="core_sig_movie_type_mod_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="userinteractionsignal",
            index=models.Index(
                fields=["episode", "signal_type", "-created_date"],
                name="core_sig_episode_type_mod_idx",
            ),
        ),
    ]
