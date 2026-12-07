"""Import the places of the Tanach from OpenBible.info's Bible geocoding data.

    # data/ancient.jsonl from https://github.com/openbibleinfo/Bible-Geocoding-Data
    manage.py import_openbible_places /path/to/ancient.jsonl [--dry-run]

The data is CC BY 4.0: the credit "Place data: OpenBible.info, CC BY 4.0" is shown
under every map. A place keeps its OpenBible id, so running this again updates the
places and replaces their verses. The file is not in the repository.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.images.api import import_places


class Command(BaseCommand):
    help = "Import places and their verses from OpenBible's ancient.jsonl."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("jsonl", type=Path)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *, jsonl: Path, dry_run: bool, **options: object) -> None:
        if not jsonl.is_file():
            raise CommandError(f"No such file: {jsonl}")
        report = import_places(jsonl, dry_run=dry_run)
        prefix = "Dry run, nothing written. Would have: " if dry_run else ""
        self.stdout.write(
            f"{prefix}{report.places} places with {report.mentions} verses in the Tanach "
            f"({report.without_position} without a position); skipped "
            f"{report.skipped_not_tanach} verses outside the Nevi'im and Ketuvim (the Torah and the New Testament) and "
            f"{report.skipped_unknown_verse} the library does not have."
        )
        for problem in report.problems[:10]:
            self.stderr.write(f"  {problem}")
