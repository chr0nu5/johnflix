# Generated manually

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="subtitle",
            name="time_offset",
            field=models.FloatField(blank=True, default=0.0, null=True),
        ),
    ]
