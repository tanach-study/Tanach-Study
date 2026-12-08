"""Create the default 'Take the challenge' levels (spec 74): Torah, Haftara and
Tehillim first. Safe to run again; existing levels are kept.

    uv run python manage.py seed_challenge_levels
"""

from django.core.management.base import BaseCommand

from tssite.progress.api import seed_challenge_levels


class Command(BaseCommand):
    help = "Create the default reading-challenge levels."

    def handle(self, *args: object, **options: object) -> None:
        self.stdout.write(f"created {seed_challenge_levels()} level(s)")
