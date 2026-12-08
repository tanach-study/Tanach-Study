"""Send the weekly Shabbat reader emails that are due now (spec 68).

Run every 15 minutes by a scheduler, next to `send_weekly_email`. Each
subscriber gets one a week, Thursday at READER_SEND_HOUR their time (Wednesday
when Thursday is a yom tov), never on Shabbat or yom tov, and only once staff
have approved that week. Does nothing while SHABBAT_READER_ENABLED is off.

    uv run python manage.py send_shabbat_reader --dry-run
"""

import datetime

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from tssite.reminders.api import send_due_reader


class Command(BaseCommand):
    help = "Send the Shabbat reader emails that are due now."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run", action="store_true", help="list who is due; send nothing"
        )
        parser.add_argument(
            "--now", help="pretend it is this time (ISO 8601 with a zone), for testing"
        )

    def handle(self, *args: object, **options: object) -> None:
        now = timezone.now()
        if options["now"]:
            now = datetime.datetime.fromisoformat(str(options["now"]))
            if now.tzinfo is None:
                raise CommandError("--now needs a time zone, e.g. 2026-12-10T23:00Z")
        report = send_due_reader(now, dry_run=bool(options["dry_run"]))
        verb = "would send" if options["dry_run"] else "sent"
        self.stdout.write(f"{verb} {len(report.sent)}, failed {len(report.failed)}")
        for reason, count in sorted(report.skipped.items()):
            self.stdout.write(f"  skipped {count}: {reason}")
        if report.failed:
            raise CommandError(f"{len(report.failed)} email(s) failed")
