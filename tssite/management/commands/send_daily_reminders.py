"""Send the daily reminder emails that are due now.

Run every 15 minutes by a scheduler (see docs/architecture.md, "Daily email
reminders"). Each learner gets at most one a day, at their chosen time in their
time zone; running it more often, or twice at once, sends nothing extra.

    uv run python manage.py send_daily_reminders            # needs REMINDERS_ENABLED
    uv run python manage.py send_daily_reminders --dry-run  # who would get one
"""

import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from tssite.reminders.api import send_due_reminders


class Command(BaseCommand):
    help = "Send the daily reminder emails that are due now."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run", action="store_true", help="list who is due; send nothing"
        )
        parser.add_argument(
            "--now", help="pretend it is this time (ISO 8601 with a zone), for testing"
        )

    def handle(self, *args: object, **options: object) -> None:
        dry_run = bool(options["dry_run"])
        if not dry_run and not settings.REMINDERS_ENABLED:
            raise CommandError(
                "Reminders are off (set REMINDERS_ENABLED=true); try --dry-run."
            )
        now = timezone.now()
        if options["now"]:
            now = datetime.datetime.fromisoformat(str(options["now"]))
            if now.tzinfo is None:
                raise CommandError("--now needs a time zone, e.g. 2026-12-07T12:00Z")
        report = send_due_reminders(now, dry_run=dry_run)
        verb = "would send" if dry_run else "sent"
        self.stdout.write(f"{verb} {len(report.sent)}, failed {len(report.failed)}")
        for reason, count in sorted(report.skipped.items()):
            self.stdout.write(f"  skipped {count}: {reason}")
        if report.failed:
            raise CommandError(f"{len(report.failed)} reminder(s) failed")
