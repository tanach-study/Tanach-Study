from django.core.management.base import BaseCommand, CommandParser
from django.utils import timezone

from tssite.ask.api import send_teacher_answers


class Command(BaseCommand):
    help = (
        "Email learners whose Ask a teacher question was answered in a class (S24). "
        "Run it with the reminders (every 15 minutes). Nothing goes out on שבת or "
        "יום טוב in the learner's time zone; those wait until it is over."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args: object, dry_run: bool, **options: object) -> None:
        report = send_teacher_answers(timezone.now(), dry_run=dry_run)
        prefix = "would send" if dry_run else "sent"
        self.stdout.write(
            f"{prefix} {len(report.sent)}; waiting for שבת/יום טוב to end "
            f"{len(report.waiting)}; skipped {len(report.skipped)}"
        )
