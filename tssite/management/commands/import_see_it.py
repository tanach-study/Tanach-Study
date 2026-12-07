"""Import a "See it" picture set: its JSON file and the image files beside it.

    manage.py import_see_it /path/to/see-it-shoftim.json [--dry-run] [--overwrite]

Everything arrives as pending (pictures) and suggested (uses): nothing is public
until it has been approved in the admin (/admin/tssite/image/review/). Safe to
run again; see `tssite.images.importer`. Files go to the CDN bucket under
`assets/images/`, or, in development with LOCAL_CDN_ROOT set, to that folder.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.images.api import (
    ImportProblems,
    ImportReport,
    LocalStore,
    default_store,
    import_pilot,
)


class Command(BaseCommand):
    help = "Import a See it picture set (JSON plus image files); all pending."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("json_file", type=Path)
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Check the file and show what would change; write nothing.",
        )
        parser.add_argument(
            "--overwrite",
            action="store_true",
            help="Upload files again even if they are already in storage.",
        )
        parser.add_argument(
            "--storage-root",
            type=Path,
            default=None,
            help="Write files to this folder instead of the configured storage.",
        )

    def handle(
        self,
        *,
        json_file: Path,
        dry_run: bool,
        overwrite: bool,
        storage_root: Path | None,
        **options: object,
    ) -> None:
        if not json_file.is_file():
            raise CommandError(f"No such file: {json_file}")
        store = LocalStore(storage_root) if storage_root else default_store()
        try:
            report = import_pilot(
                json_file, store, overwrite=overwrite, dry_run=dry_run
            )
        except ImportProblems as error:
            for problem in error.problems:
                self.stderr.write(f"  {problem}")
            raise CommandError(
                f"{len(error.problems)} problem(s); nothing was imported."
            ) from error
        self._print(report, dry_run)

    def _print(self, report: ImportReport, dry_run: bool) -> None:
        pictures = (
            f"pictures: {report.images_created} new, {report.images_updated} updated; "
            f"uses: {report.uses_created} new, {report.uses_updated} updated"
        )
        if dry_run:
            self.stdout.write(f"Dry run, nothing written. Would have {pictures}.")
        else:
            self.stdout.write(
                f"{pictures}; files: {report.files_uploaded} uploaded "
                f"({report.thumbs_uploaded} thumbnails), "
                f"{report.files_kept} already there."
            )
        if report.images_sent_back:
            self.stdout.write(
                "Sent back to the review queue: " + ", ".join(report.images_sent_back)
            )
        if not dry_run:
            self.stdout.write("Review them at /admin/tssite/image/review/.")
