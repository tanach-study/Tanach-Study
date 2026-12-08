"""Send the daily SMS or Telegram messages that are due now (spec 75), and answer
the replies that came in on Shabbat or yom tov.

Run every 15 minutes by a scheduler, once per channel, next to
`send_daily_reminders` and `send_daily_whatsapp`:

    uv run python manage.py send_daily_messages --channel sms --dry-run

Each channel is off until its setting is on: SMS_ENABLED (D-37),
TELEGRAM_ENABLED (D-40).
"""

import datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone

from tssite.reminders.api import (
    Channel,
    Send,
    answer_waiting,
    default_sms_sender,
    default_telegram_sender,
    send_due_texts,
)


def _enabled(channel: str) -> bool:
    if channel == Channel.SMS:
        return bool(settings.SMS_ENABLED)
    return bool(settings.TELEGRAM_ENABLED)


def real_sender(channel: str) -> Send:
    if channel == Channel.SMS:
        return default_sms_sender().send_text
    return default_telegram_sender().send_text


class Command(BaseCommand):
    help = "Send the daily SMS or Telegram messages that are due now."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--channel", required=True, choices=["sms", "telegram"])
        parser.add_argument(
            "--dry-run", action="store_true", help="list who is due; send nothing"
        )
        parser.add_argument(
            "--now", help="pretend it is this time (ISO 8601 with a zone), for testing"
        )

    def handle(self, *args: object, **options: object) -> None:
        channel = str(options["channel"])
        dry_run = bool(options["dry_run"])
        if not _enabled(channel) and not dry_run:
            raise CommandError(f"{channel} is off (see the settings); try --dry-run.")
        now = timezone.now()
        if options["now"]:
            now = datetime.datetime.fromisoformat(str(options["now"]))
            if now.tzinfo is None:
                raise CommandError("--now needs a time zone, e.g. 2026-12-07T12:00Z")

        def nothing(to: str, text: str) -> str:
            return ""

        send: Send = nothing if dry_run else real_sender(channel)
        answered = 0 if dry_run else answer_waiting(channel, now, send)
        report = send_due_texts(channel, now, send, dry_run=dry_run)
        verb = "would send" if dry_run else "sent"
        self.stdout.write(
            f"{channel}: {verb} {len(report.sent)}, failed {len(report.failed)}, "
            f"answered {answered} waiting"
        )
        for reason, count in sorted(report.skipped.items()):
            self.stdout.write(f"  skipped {count}: {reason}")
        if report.failed:
            raise CommandError(f"{len(report.failed)} message(s) failed")
