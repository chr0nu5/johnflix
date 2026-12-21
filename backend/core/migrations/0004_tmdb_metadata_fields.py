# Generated migration for TMDB metadata fields

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_alter_content_cover_alter_episode_cover_and_more"),
    ]

    operations = [
        # Add TMDB ID to Genre
        migrations.AddField(
            model_name="genre",
            name="tmdb_id",
            field=models.IntegerField(blank=True, null=True, unique=True),
        ),
        # Add TMDB ID to Tag
        migrations.AddField(
            model_name="tag",
            name="tmdb_id",
            field=models.IntegerField(blank=True, null=True, unique=True),
        ),
        # Add TMDB fields to Movie
        migrations.AddField(
            model_name="movie",
            name="tagline",
            field=models.CharField(blank=True, max_length=500, null=True),
        ),
        migrations.AddField(
            model_name="movie",
            name="tmdb_rating",
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="movie",
            name="tmdb_votes",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="movie",
            name="tmdb_popularity",
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="movie",
            name="original_language",
            field=models.CharField(blank=True, max_length=10, null=True),
        ),
        migrations.AddField(
            model_name="movie",
            name="budget",
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="movie",
            name="revenue",
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="movie",
            name="keywords",
            field=models.TextField(blank=True, null=True),
        ),
    ]
