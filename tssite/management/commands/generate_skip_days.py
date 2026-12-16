import json

from django.core.management.base import BaseCommand, CommandParser

from tssite.schedules import holidays


class Command(BaseCommand):
    help = (
        "Write the days with no class for a holiday to tssite/schedules/data/skip_days.json "
        "(see tssite/schedules/holidays.py). Run it, and commit the file, when the tests say "
        "it is running out."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--first-year", type=int, default=holidays.FIRST_YEAR)
        parser.add_argument("--last-year", type=int, default=holidays.LAST_YEAR)

    def handle(
        self, *args: object, first_year: int, last_year: int, **options: object
    ) -> None:
        calendars = {
            calendar: holidays.compute_skip_days(first_year, last_year, calendar)
            for calendar in holidays.CALENDARS
        }
        data = {
            "first": f"{first_year}-01-01",
            "last": f"{last_year}-12-31",
            "calendars": {
                calendar: {d.isoformat(): name for d, name in days.items()}
                for calendar, days in calendars.items()
            },
        }
        with open(holidays.SKIP_DAYS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        counts = ", ".join(f"{len(days)} {c}" for c, days in calendars.items())
        self.stdout.write(f"{counts} days, {first_year} to {last_year}")
