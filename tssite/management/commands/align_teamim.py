import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser
from pydantic import ValidationError

from tssite.media.api import TeamimReading
from tssite.transcripts.api import (
    ALIGNERS,
    TimingsError,
    TimingsFile,
    reading_verses,
    timings_from_file,
    write_timings,
)


class Command(BaseCommand):
    help = (
        "Word timings for טעמים readings (spec 50; D-33, O-9). --from-json FILE "
        "imports timings made by an aligner on the job host; --aligner stub "
        "spreads the words evenly (never served, for trying the page). Rows are "
        "written unchecked: the page shows a reading's words only after a person "
        "marks them checked in the admin. Checked rows are never replaced."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--reading", type=int, action="append", default=[])
        parser.add_argument("--sefer", help="a book's slug, e.g. shofetim")
        parser.add_argument("--aligner", choices=sorted(ALIGNERS))
        parser.add_argument("--from-json", type=Path, dest="from_json")
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self,
        *args: object,
        reading: list[int],
        sefer: str | None,
        aligner: str | None,
        from_json: Path | None,
        dry_run: bool,
        **options: object,
    ) -> None:
        if from_json is not None:
            self._import(from_json, dry_run)
            return
        if aligner is None:
            raise CommandError("give --from-json FILE or --aligner stub")
        if not reading and not sefer:
            raise CommandError("give --reading N (one or more) or --sefer SLUG")
        readings = TeamimReading.objects.select_related(
            "recording__part__unit__book", "reader"
        )
        if reading:
            readings = readings.filter(pk__in=reading)
        if sefer:
            readings = readings.filter(recording__part__unit__book__slug=sefer)
        chosen = ALIGNERS[aligner]
        for row in readings.order_by("recording__part__unit__sequence", "id"):
            verses = reading_verses(row)
            if not verses:
                self.stderr.write(f"skipped reading {row.pk}: no text for it")
                continue
            timings = chosen.align(row, verses)
            if dry_run:
                self.stdout.write(f"would write {len(timings)} words for {row.pk}")
                continue
            written = write_timings(row, timings, chosen.name)
            self.stdout.write(
                f"reading {row.pk}: {written.created} words ({chosen.name}, unchecked)"
            )

    def _import(self, path: Path, dry_run: bool) -> None:
        try:
            data = TimingsFile.model_validate(json.loads(path.read_text("utf-8")))
        except (OSError, ValueError, ValidationError) as error:
            raise CommandError(f"{path}: {error}") from error
        row = (
            TeamimReading.objects.select_related("recording__part__unit__book")
            .filter(pk=data.reading)
            .first()
        )
        if row is None:
            raise CommandError(f"no teamim reading {data.reading}")
        try:
            timings = timings_from_file(data, reading_verses(row))
        except TimingsError as error:
            raise CommandError(f"{path}: {error}") from error
        if dry_run:
            self.stdout.write(f"(dry run) {len(timings)} words look right")
            return
        written = write_timings(row, timings, data.aligner)
        self.stdout.write(
            f"reading {row.pk}: {written.created} words imported (unchecked); "
            f"{written.kept_checked} checked words kept"
        )
