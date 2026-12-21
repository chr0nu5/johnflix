from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0022_screening")]

    operations = [
        migrations.AddField(
            model_name="movie",
            name="source_sha256",
            field=models.CharField(max_length=64, null=True, editable=False, db_index=True),
        ),
    ]
