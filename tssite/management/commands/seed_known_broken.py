from django.core.management.base import BaseCommand

from tssite.media.api import known_broken, mark_known_broken


class Command(BaseCommand):
    help = (
        "Mark the recordings at the addresses the December 2026 library audit "
        "found returning 404 (tssite/media/data/known_broken.json), so their "
        "players show 'This recording is being restored' before the first "
        "check_media crawl. Only recordings never checked are touched, and it is "
        "safe to run again. Writes nothing to the CDN."
    )

    def handle(self, *args: object, **options: object) -> None:
        entries = known_broken()
        marked, unmatched = mark_known_broken(entries)
        self.stdout.write(
            f"{len(entries)} known-broken addresses: marked {marked} "
            f"recordings/readings, {unmatched} addresses matched nothing "
            "(already checked, or not in this database)"
        )
