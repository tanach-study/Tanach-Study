"""Delete reading-practice recordings older than PRACTICE_AUDIO_DAYS, and those of
deleted accounts, from the private practice bucket (spec 74, O-14). The attempts
and their scores stay. Run daily once PRACTICE_AUDIO_BUCKET is set.

    uv run python manage.py prune_practice_audio
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from tssite.progress.api import default_practice_store, prune_practice_audio


class Command(BaseCommand):
    help = "Delete old and orphaned reading-practice recordings."

    def handle(self, *args: object, **options: object) -> None:
        store = default_practice_store()
        if store is None:
            self.stdout.write(
                "No practice bucket (PRACTICE_AUDIO_BUCKET): nothing kept."
            )
            return
        report = prune_practice_audio(
            store, timezone.now(), days=settings.PRACTICE_AUDIO_DAYS
        )
        self.stdout.write(f"deleted {report.deleted}, failed {len(report.failed)}")
        if report.failed:
            raise CommandError(f"{len(report.failed)} could not be deleted")
