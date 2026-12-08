from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.transcripts.api import import_transcripts, read_files


class Command(BaseCommand):
    help = (
        "Import machine transcripts (the pilot's JSON: meta.url plus segments "
        "with start, end and text in seconds) as hidden drafts, status=machine. "
        "Takes files, folders, or JSON Lines (.jsonl, .jsonl.gz). A recording is "
        "found by its audio address, else by book, perek, part and teacher. A "
        "transcript a person has started to review is never overwritten. "
        "--dry-run reports and writes nothing."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("paths", nargs="+", type=Path)
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self, *args: object, paths: list[Path], dry_run: bool, **options: object
    ) -> None:
        missing = [str(p) for p in paths if not p.exists()]
        if missing:
            raise CommandError(f"not found: {', '.join(missing)}")
        try:
            report = import_transcripts(read_files(paths), dry_run=dry_run)
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        prefix = "(dry run) " if dry_run else ""
        self.stdout.write(prefix + report.summary())
        for where, why in report.skipped:
            self.stderr.write(f"skipped {where}: {why}")
