from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

from tssite.legacy.backfill import backfill


def copy_legacy_rows_again(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Catch up with whatever was edited in the old admin since 0036 ran.

    From this release the pages, feeds and admin use the normalized tables, and the
    old ones are no longer written. Running this at deploy time, before the new
    container starts, leaves a window of seconds in which an edit made through the
    old container's admin could be missed; the old tables stay until a later
    release, and `manage.py backfill_library` copies any such edit afterwards.
    """
    backfill(apps)


class Migration(migrations.Migration):
    dependencies = [
        ("tssite", "0036_backfill_normalized_library"),
    ]

    operations = [
        migrations.RunPython(copy_legacy_rows_again, migrations.RunPython.noop),
    ]
