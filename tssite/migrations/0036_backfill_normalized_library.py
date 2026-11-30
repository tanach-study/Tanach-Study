from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

from tssite.legacy.backfill import backfill


def copy_legacy_rows(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    report = backfill(apps)
    real = [conflict for conflict in report.conflicts if not conflict.cosmetic]
    if real:
        print(
            f"\n  backfill: {len(real)} nodes had rows that disagree; the first row "
            "in page order won (manage.py backfill_library --report lists them)"
        )


class Migration(migrations.Migration):
    dependencies = [
        ("tssite", "0035_normalized_library_and_media"),
    ]

    operations = [
        # Reversing only empties the new tables again (the 0035 migration drops them).
        migrations.RunPython(copy_legacy_rows, migrations.RunPython.noop),
    ]
