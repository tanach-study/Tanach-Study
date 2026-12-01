from django.db import migrations


class Migration(migrations.Migration):
    """This step copied the legacy `Class`, `Teamim` and `TalmudStudy` rows into the
    new tables. The legacy tables are gone, so it does nothing now (a new database
    has no legacy rows to copy)."""

    dependencies = [
        ("tssite", "0035_normalized_library_and_media"),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, migrations.RunPython.noop),
    ]
