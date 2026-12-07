from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.catalog.api import descriptions


class Command(BaseCommand):
    help = (
        "Import class descriptions and topics from a CSV: recording_id, or "
        "program, sefer, perek (part, teacher) to name the class, and "
        "description and/or topics. Blank cells change nothing; running it "
        "again changes nothing; rows that match no class, or several, are listed."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("csv", type=Path)
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self, *args: object, csv: Path, dry_run: bool, **options: object
    ) -> None:
        try:
            report = descriptions.import_descriptions(
                csv.read_text(encoding="utf-8"), dry_run=dry_run
            )
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        prefix = "would update" if dry_run else "updated"
        self.stdout.write(
            f"{prefix} {report.updated}; unchanged {report.unchanged}; "
            f"no match {len(report.unmatched)}; ambiguous {len(report.ambiguous)}"
        )
        for line in [*report.unmatched, *report.ambiguous]:
            self.stderr.write(line)
