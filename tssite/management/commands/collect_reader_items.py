"""Gather a week's pieces for the Shabbat reader from the writers' feeds
(spec 68). Sources without a feed are entered by hand in admin.

    uv run python manage.py collect_reader_items              # this week
    uv run python manage.py collect_reader_items --shabbat 2026-12-12

Reads feeds only when READER_FETCH_ENABLED is on. Pieces start without a
synopsis; staff write or check each one, then approve the week in admin.
"""

import datetime

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from tssite.content.api import collect_week, default_fetcher, published_sources
from tssite.schedules.api import shabbat_of


class Command(BaseCommand):
    help = "Gather this week's Shabbat reader pieces from the writers' feeds."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--shabbat", help="the Shabbat (YYYY-MM-DD); default this week"
        )

    def handle(self, *args: object, **options: object) -> None:
        value = options["shabbat"]
        shabbat = (
            datetime.date.fromisoformat(str(value))
            if value
            else shabbat_of(timezone.localdate())
        )
        if shabbat.weekday() != 5:
            raise CommandError(f"{shabbat} is not a Shabbat")
        fetcher = default_fetcher()
        if fetcher is None:
            self.stdout.write("READER_FETCH_ENABLED is off: enter pieces in admin.")
            return
        sources = published_sources().exclude(feed_url="")
        for key, count in collect_week(shabbat, fetcher, sources).items():
            self.stdout.write(f"{key}: {count} new")
