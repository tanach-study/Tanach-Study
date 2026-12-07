"""Send the daily WhatsApp messages that are due now, and answer the replies
that came in on Shabbat or yom tov.

Run every 15 minutes by a scheduler, next to `send_daily_reminders`. Off until
WHATSAPP_ENABLED=1 and the Cloud API settings are in place (decision D-6).

    uv run python manage.py send_daily_whatsapp --dry-run  # who would get one
"""

import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from tssite.reminders.api import (
    FakeSender,
    answer_pending,
    default_whatsapp_sender,
    send_due_whatsapp,
)


class Command(BaseCommand):
    help = "Send the daily WhatsApp messages that are due now."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run", action="store_true", help="list who is due; send nothing"
        )
        parser.add_argument(
            "--now", help="pretend it is this time (ISO 8601 with a zone), for testing"
        )

    def handle(self, *args: object, **options: object) -> None:
        dry_run = bool(options["dry_run"])
        if not settings.WHATSAPP_ENABLED and not dry_run:
            raise CommandError(
                "WhatsApp is off (set WHATSAPP_ENABLED=1 once D-6 is decided); "
                "try --dry-run."
            )
        now = timezone.now()
        if options["now"]:
            now = datetime.datetime.fromisoformat(str(options["now"]))
            if now.tzinfo is None:
                raise CommandError("--now needs a time zone, e.g. 2026-12-07T12:00Z")
        sender = FakeSender() if dry_run else default_whatsapp_sender()
        answered = 0 if dry_run else answer_pending(now, sender)
        report = send_due_whatsapp(now, sender, dry_run=dry_run)
        verb = "would send" if dry_run else "sent"
        self.stdout.write(
            f"{verb} {len(report.sent)}, failed {len(report.failed)}, "
            f"answered {answered} waiting repl{'y' if answered == 1 else 'ies'}"
        )
        for reason, count in sorted(report.skipped.items()):
            self.stdout.write(f"  skipped {count}: {reason}")
        if report.failed:
            raise CommandError(f"{len(report.failed)} message(s) failed")
