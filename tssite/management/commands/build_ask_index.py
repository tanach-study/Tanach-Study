from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.ask.api import IndexReport, import_pilot_file, index_published_transcripts


class Command(BaseCommand):
    help = (
        "Cut transcripts into the timed passages Ask searches (spec 52). Reads the "
        "pilot transcript JSON files (meta + segments) in a folder and matches each "
        "to its recording by the audio file name, or sefer, perek, part and teacher. "
        "Passages are stored hidden (machine drafts, C-3) unless --publish is given "
        "for transcripts a person has reviewed. Running it again replaces them. "
        "With --transcripts instead of a folder, it reads every published Release 7 "
        "transcript (spec 46) and stores its passages published, linked to it."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("folder", type=Path, nargs="?")
        parser.add_argument("--transcripts", action="store_true")
        parser.add_argument("--seconds", type=int, default=45)
        parser.add_argument("--publish", action="store_true")
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self,
        *args: object,
        folder: Path | None,
        transcripts: bool,
        seconds: int,
        publish: bool,
        dry_run: bool,
        **options: object,
    ) -> None:
        if seconds < 10:
            raise CommandError("--seconds must be at least 10")
        report = IndexReport()
        if transcripts:
            index_published_transcripts(report, seconds=seconds, dry_run=dry_run)
            prefix = "would store" if dry_run else "stored"
            self.stdout.write(
                f"{prefix} {report.passages} passages from {report.files} "
                "published transcripts (published)"
            )
            return
        if folder is None or not folder.is_dir():
            raise CommandError(f"{folder} is not a folder (or pass --transcripts)")
        for path in sorted(folder.glob("*.json")):
            try:
                import_pilot_file(
                    path, report, seconds=seconds, publish=publish, dry_run=dry_run
                )
            except (OSError, ValueError) as error:
                self.stderr.write(f"{path.name}: {error}")
        prefix = "would store" if dry_run else "stored"
        state = "published" if publish else "hidden until reviewed"
        self.stdout.write(
            f"{prefix} {report.passages} passages from {report.files} files ({state}); "
            f"no match {len(report.unmatched)}; ambiguous {len(report.ambiguous)}"
        )
        for line in [*report.unmatched, *report.ambiguous]:
            self.stderr.write(line)
