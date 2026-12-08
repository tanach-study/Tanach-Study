from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.content.api import import_links


class Command(BaseCommand):
    help = (
        "Import hand-mapped Go further links from a CSV: resource, url, one of "
        "sefer (+perek) / mishna_ref / daf_ref, and optionally title, synopsis, "
        "language, status, sort. New links are drafts unless the row says "
        "published; a published link is never changed by an import."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("csv", type=Path)
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self, *args: object, csv: Path, dry_run: bool, **options: object
    ) -> None:
        try:
            report = import_links(csv.read_text(encoding="utf-8"), dry_run=dry_run)
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        prefix = "would be" if dry_run else ""
        self.stdout.write(
            f"{prefix} created {report.created}; updated {report.updated}; "
            f"unchanged {report.unchanged}; kept published {report.kept_published}; "
            f"problems {len(report.problems)}".strip()
        )
        for line in report.problems:
            self.stderr.write(line)
