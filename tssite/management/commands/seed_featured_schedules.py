import datetime
from dataclasses import dataclass

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from tssite.schedules.api import Schedule, get_track


@dataclass(frozen=True)
class Featured:
    slug: str
    name: str
    track: str
    per_day: int
    # None: settings.SHNAYIM_START_DATE (decision D-11)
    start: datetime.date | None


FEATURED = (
    Featured("shnayim-leyom", "שניים ליום with the WhatsApp group", "shnayim", 2, None),
    Featured(
        "daily-parasha", "Daily Parasha", "parasha-daily", 1, datetime.date(2026, 1, 1)
    ),
    Featured(
        "mishna-5787",
        "Mishna in a year 5787",
        "mishna-year",
        1,
        datetime.date(2026, 9, 13),
    ),
    Featured("daf-yomi", "Daf Yomi", "daf-yomi", 1, datetime.date(2020, 1, 5)),
)


class Command(BaseCommand):
    help = (
        "Create (or update) the featured schedules anyone can follow. Safe to run "
        "again: it matches them by slug. A schedule whose track is not in this "
        "release yet is skipped."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--shnayim-start",
            type=datetime.date.fromisoformat,
            help="start date of שניים ליום (default: settings.SHNAYIM_START_DATE)",
        )

    def handle(
        self, *args: object, shnayim_start: datetime.date | None, **options: object
    ) -> None:
        default_start = shnayim_start or datetime.date.fromisoformat(
            settings.SHNAYIM_START_DATE
        )
        for item in FEATURED:
            if item.track == "mishna-year" and not settings.MISHNA_YEAR_PUBLISHED:
                self.stdout.write(
                    f"skipped {item.slug}: MISHNA_YEAR_PUBLISHED is off (D-12)"
                )
                continue
            if get_track(item.track) is None:
                self.stdout.write(f"skipped {item.slug}: no {item.track} track yet")
                continue
            _schedule, created = Schedule.objects.update_or_create(
                slug=item.slug,
                defaults={
                    "name": item.name,
                    "track": item.track,
                    "per_day": item.per_day,
                    "start_date": item.start or default_start,
                    "is_featured": True,
                    "active": True,
                    "owner": None,
                    "timezone": "America/New_York",
                },
            )
            self.stdout.write(f"{'created' if created else 'updated'} {item.slug}")
