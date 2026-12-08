"""Send the Friday-morning printable packets that are due now (N2, J4a).

Run every 15 minutes by a scheduler, next to `send_daily_reminders` and
`send_weekly_email`. A learner who opted in gets one a week, on Friday morning in
their own time zone (the last day before it that is not a yom tov when Friday is
one). Off until FRIDAY_PACKET_ENABLED and the print center (PRINT_CENTER_ENABLED,
D-17) are on.

    uv run python manage.py send_friday_packet --dry-run   # who would get one
"""

import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from tssite.reminders.api import send_due_friday_packets


class Command(BaseCommand):
    help = "Send the Friday packet emails that are due now."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run", action="store_true", help="list who is due; send nothing"
        )
        parser.add_argument(
            "--now", help="pretend it is this time (ISO 8601 with a zone), for testing"
        )

    def handle(self, *args: object, **options: object) -> None:
        dry_run = bool(options["dry_run"])
        if not settings.FRIDAY_PACKET_ENABLED or not settings.PRINT_CENTER_ENABLED:
            raise CommandError(
                "The Friday packet is off (it needs FRIDAY_PACKET_ENABLED=1 and "
                "PRINT_CENTER_ENABLED=1)."
            )
        if not dry_run and not settings.REMINDERS_ENABLED:
            raise CommandError(
                "Reminders are off (set REMINDERS_ENABLED=true); try --dry-run."
            )
        now = timezone.now()
        if options["now"]:
            now = datetime.datetime.fromisoformat(str(options["now"]))
            if now.tzinfo is None:
                raise CommandError("--now needs a time zone, e.g. 2026-12-11T13:00Z")
        report = send_due_friday_packets(now, dry_run=dry_run)
        verb = "would send" if dry_run else "sent"
        self.stdout.write(f"{verb} {len(report.sent)}, failed {len(report.failed)}")
        for reason, count in sorted(report.skipped.items()):
            self.stdout.write(f"  skipped {count}: {reason}")
        if report.failed:
            raise CommandError(f"{len(report.failed)} email(s) failed")
