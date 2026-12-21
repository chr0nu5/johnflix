"""
Search v2 infrastructure (Postgres only).

Adds trigger-maintained ``search_doc`` tsvector columns + GIN indexes and
trigram indexes on the title columns of core_movie / core_media /
core_episode / core_content. Everything is raw SQL guarded by vendor ==
"postgresql" (same pattern as 0016): the columns are intentionally invisible
to the Django ORM so sqlite (test suite) stays untouched and models.py does
not change. core/search.py degrades gracefully when this migration has not
been applied.
"""

from django.db import migrations

# table -> ordered (column, tsvector weight)
SEARCH_DOCS = {
    "core_movie": (
        ("title", "A"),
        ("tagline", "B"),
        ("description", "C"),
        ("keywords", "D"),
    ),
    "core_media": (
        ("name", "A"),
        ("description", "C"),
    ),
    "core_episode": (
        ("title", "A"),
        ("description", "C"),
    ),
    "core_content": (
        ("name", "A"),
    ),
}

# table -> title-ish column that gets a gin_trgm_ops index
TRIGRAM_COLUMNS = {
    "core_movie": "title",
    "core_media": "name",
    "core_episode": "title",
    "core_content": "name",
}


def _doc_expression(prefix, columns):
    """setweight(to_tsvector('simple', unaccent(coalesce(...))), 'X') || ..."""
    parts = [
        "setweight(to_tsvector('simple', "
        f"unaccent(coalesce({prefix}{column}, ''))), '{weight}')"
        for column, weight in columns
    ]
    return " || ".join(parts)


def _apply_search_infra(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return  # sqlite test suite: total no-op
    execute = schema_editor.execute

    execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    execute("CREATE EXTENSION IF NOT EXISTS unaccent")

    for table, columns in SEARCH_DOCS.items():
        function = f"{table}_search_doc_refresh"
        trigger = f"{table}_search_doc_trg"

        execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS search_doc tsvector")

        execute(
            f"CREATE OR REPLACE FUNCTION {function}() RETURNS trigger AS $$\n"
            "BEGIN\n"
            f"    NEW.search_doc := {_doc_expression('NEW.', columns)};\n"
            "    RETURN NEW;\n"
            "END\n"
            "$$ LANGUAGE plpgsql"
        )
        execute(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
        execute(
            f"CREATE TRIGGER {trigger} BEFORE INSERT OR UPDATE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION {function}()"
        )

        execute(
            f"CREATE INDEX IF NOT EXISTS {table}_search_doc_gin "
            f"ON {table} USING gin (search_doc)"
        )
        trgm_column = TRIGRAM_COLUMNS[table]
        execute(
            f"CREATE INDEX IF NOT EXISTS {table}_{trgm_column}_trgm "
            f"ON {table} USING gin ({trgm_column} gin_trgm_ops)"
        )

        # Backfill existing rows (the trigger keeps them fresh afterwards).
        execute(f"UPDATE {table} SET search_doc = {_doc_expression('', columns)}")


def _drop_search_infra(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    execute = schema_editor.execute
    for table in SEARCH_DOCS:
        trgm_column = TRIGRAM_COLUMNS[table]
        execute(f"DROP TRIGGER IF EXISTS {table}_search_doc_trg ON {table}")
        execute(f"DROP FUNCTION IF EXISTS {table}_search_doc_refresh()")
        execute(f"DROP INDEX IF EXISTS {table}_search_doc_gin")
        execute(f"DROP INDEX IF EXISTS {table}_{trgm_column}_trgm")
        execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS search_doc")
    # Extensions (pg_trgm/unaccent) are left installed on purpose: they are
    # harmless and may be shared with other features.


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0018_signal_types"),
    ]

    operations = [
        migrations.RunPython(_apply_search_infra, _drop_search_infra),
    ]
