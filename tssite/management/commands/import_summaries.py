from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.content.api import import_csv


class Command(BaseCommand):
    help = (
        "Import past perek summaries from a CSV (date, sefer, perek, language, "
        "text, source) made from the WhatsApp export. Imported as drafts unless "
        "--publish; a published summary is never overwritten; rows with no "
        "matching perek are listed."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("csv", type=Path)
        parser.add_argument("--publish", action="store_true")

    def handle(
        self, *args: object, csv: Path, publish: bool, **options: object
    ) -> None:
        try:
            report = import_csv(csv.read_text(encoding="utf-8"), publish=publish)
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            f"created {report.created}; updated {report.updated}; "
            f"unchanged {report.unchanged}; kept published {report.kept_published}; "
            f"could not map {len(report.unmapped)}"
        )
        for line in report.unmapped:
            self.stderr.write(line)
