import json

from django.core.management.base import BaseCommand

from tssite import holidays


class Command(BaseCommand):
    help = (
        "Write the days with no class for a holiday to tssite/data/skip_days.json "
        "(see tssite/holidays.py). Run it, and commit the file, when the tests say "
        "it is running out."
    )

    def add_arguments(self, parser):
        parser.add_argument("--first-year", type=int, default=holidays.FIRST_YEAR)
        parser.add_argument("--last-year", type=int, default=holidays.LAST_YEAR)

    def handle(self, *args, first_year, last_year, **options):
        days = holidays.compute_skip_days(first_year, last_year)
        data = {
            "first": f"{first_year}-01-01",
            "last": f"{last_year}-12-31",
            "days": {d.isoformat(): name for d, name in days.items()},
        }
        with open(holidays.SKIP_DAYS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.write("\n")
        self.stdout.write(f"{len(days)} days, {first_year} to {last_year}")
