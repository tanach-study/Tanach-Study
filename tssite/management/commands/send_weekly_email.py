"""Send the weekly "Your week in Tanach" emails that are due now.

Run every 15 minutes by a scheduler, next to `send_daily_reminders`. Each
learner gets one a week, on Sunday morning in their own time zone (the next
weekday when Sunday is a yom tov).

    uv run python manage.py send_weekly_email --dry-run   # who would get one
"""

import datetime

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from tssite.reminders.api import send_due_weekly


class Command(BaseCommand):
    help = "Send the weekly progress emails that are due now."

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
                raise CommandError("--now needs a time zone, e.g. 2026-12-13T13:00Z")
        report = send_due_weekly(now, dry_run=bool(options["dry_run"]))
        verb = "would send" if options["dry_run"] else "sent"
        self.stdout.write(f"{verb} {len(report.sent)}, failed {len(report.failed)}")
        for reason, count in sorted(report.skipped.items()):
            self.stdout.write(f"  skipped {count}: {reason}")
        if report.failed:
            raise CommandError(f"{len(report.failed)} email(s) failed")
