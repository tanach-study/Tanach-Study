"""Empty the text of old inbound messages (MESSAGE_RETENTION_DAYS, 90 by default).

The rows stay, as a count of what arrived; only what the learner wrote goes.
Run daily.
"""

from django.core.management.base import BaseCommand

from tssite.reminders.api import prune_bodies


class Command(BaseCommand):
    help = "Empty inbound message bodies older than MESSAGE_RETENTION_DAYS."

    def handle(self, *args: object, **options: object) -> None:
        self.stdout.write(f"emptied {prune_bodies()} message(s)")
