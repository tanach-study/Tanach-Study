"""Import the daily perek summaries from a CSV, as drafts.

    manage.py import_summaries summaries.csv [--publish]

Columns: date (YYYY-MM-DD, may be empty), sefer (the site's slug, e.g. yehoshua),
perek, language (en or he), text, url (may be empty). A published summary is
never replaced.
"""

import argparse
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from tssite.catalog.api import catalog
from tssite.library.api import summaries


class Command(BaseCommand):
    help = "Import daily perek summaries from a CSV, as drafts."

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("path", type=Path)
        parser.add_argument(
            "--publish", action="store_true", help="Publish the rows at once"
        )

    def handle(self, path: Path, publish: bool, **options: object) -> None:
        if not path.is_file():
            raise CommandError(f"No such file: {path}")
        with path.open(encoding="utf-8-sig", newline="") as source:
            report = summaries.import_csv(
                source, catalog.NACH_DIVISIONS, publish_rows=publish
            )
        for problem in report.problems:
            self.stderr.write(problem)
        self.stdout.write(
            f"{report.created} created, {report.updated} updated, "
            f"{report.kept_published} kept (already published), "
            f"{len(report.problems)} skipped"
        )
