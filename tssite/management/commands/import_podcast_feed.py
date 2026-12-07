from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.catalog.api import podcast_import


class Command(BaseCommand):
    help = (
        "Import a teacher's public podcast feed as Recordings. Writing needs the "
        "source's setting (IMPORT_DANA, IMPORT_SOFFER: OFF until the teacher's "
        "permission, decision D-10); --dry-run only reads and reports."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--source", required=True, choices=sorted(podcast_import.SOURCES)
        )
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--file", type=Path, help="read the feed from a file")
        parser.add_argument(
            "--all", action="store_true", help="also list skipped items"
        )

    def handle(
        self,
        *args: object,
        source: str,
        dry_run: bool,
        file: Path | None,
        all: bool,
        **options: object,
    ) -> None:
        feed = podcast_import.SOURCES[source]
        allowed = bool(getattr(settings, feed.setting, False))
        if not dry_run and not allowed:
            self.stdout.write(
                f"{feed.setting} is off (waiting on permission, D-10): nothing "
                "written. Use --dry-run to see what would be imported."
            )
            return
        try:
            data = (
                file.read_bytes()
                if file
                else podcast_import.Urllib3Fetcher().get(feed.feed_url)
            )
        except OSError as error:
            raise CommandError(str(error)) from error
        planned = podcast_import.plan(feed, podcast_import.parse_feed(data))
        for entry in planned:
            if entry.reason in {"new", "exists"} or all:
                where = entry.place.label if entry.place else "-"
                self.stdout.write(f"{entry.reason:16} {where:24} {entry.item.title}")
        counts = {
            r: sum(1 for e in planned if e.reason == r)
            for r in ("new", "exists", "no match", "not this teacher")
        }
        self.stdout.write(", ".join(f"{n} {r}" for r, n in counts.items()))
        if dry_run:
            self.stdout.write("dry run: nothing written")
            return
        result = podcast_import.write(feed, planned)
        self.stdout.write(f"created {result.created}; already there {result.existing}")
        for title in result.no_unit:
            self.stderr.write(f"no perek on the site for: {title}")
