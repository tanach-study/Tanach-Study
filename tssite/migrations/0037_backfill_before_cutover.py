from django.db import migrations


class Migration(migrations.Migration):
    """This step repeated the copy of the legacy rows at the cutover. See 0036."""

    dependencies = [
        ("tssite", "0036_backfill_normalized_library"),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, migrations.RunPython.noop),
    ]
