"""Load the Shabbat reader's starter ten writers (spec 68, J36a; C-14),
Sephardic first, as unpublished sources for staff to check.

    uv run python manage.py seed_reader_sources

Existing sources (by key) are left as they are.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand

from tssite.content.api import ReaderSource, Status

DATA = Path(__file__).resolve().parents[2] / "content" / "data" / "reader_sources.json"


class Command(BaseCommand):
    help = "Load the Shabbat reader's starter writers (unpublished)."

    def handle(self, *args: object, **options: object) -> None:
        data = json.loads(DATA.read_text(encoding="utf-8"))
        added = 0
        for sort, row in enumerate(data["sources"]):
            _, created = ReaderSource.objects.get_or_create(
                key=row["key"],
                defaults={
                    "name": row["name"],
                    "hebrew_name": row["hebrew_name"],
                    "tradition": row["tradition"],
                    "language": row["language"],
                    "site_url": row["site_url"],
                    "permission": row["permission"],
                    "permission_note": row["note"],
                    "topics": row["topics"],
                    "status": Status.DRAFT,
                    "sort": sort * 10,
                },
            )
            added += int(created)
        self.stdout.write(f"added {added} source(s), unpublished")
