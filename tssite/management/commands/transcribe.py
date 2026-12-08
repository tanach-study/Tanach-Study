from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db.models import QuerySet

from tssite.core.files import playable_url
from tssite.media.api import Recording
from tssite.transcripts.api import (
    Job,
    NotConfigured,
    Pipeline,
    Transcript,
    estimate_dollars,
    store,
    transcriber_for,
)

PIPELINES = [Pipeline.IVRIT, Pipeline.WHISPER, Pipeline.SOFER, Pipeline.FAKE]


class Command(BaseCommand):
    help = (
        "Transcribe recordings into hidden machine drafts (spec 47). A job-host "
        "command, never the web container. --pipeline ivrit|whisper (faster-whisper "
        "on this machine; needs TRANSCRIBE_WHISPER_MODEL_DIR), sofer (Sofer.ai; "
        "needs SOFER_API_KEY and SOFER_DATA_TERMS_APPROVED, D-4/D-5) or fake. "
        "--dry-run lists the recordings, hours and outside cost and calls nothing. "
        "A transcript a person has started reviewing is never replaced."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--recording", type=int, action="append", default=[])
        parser.add_argument("--sefer", help="a book's slug, e.g. shofetim")
        parser.add_argument("--pipeline", choices=PIPELINES, default=Pipeline.IVRIT)
        parser.add_argument("--prompt", default="", help="names and terms to expect")
        parser.add_argument("--limit", type=int, default=0)
        parser.add_argument("--replace", action="store_true")
        parser.add_argument("--skip-existing", action="store_true")
        parser.add_argument("--dry-run", action="store_true")

    def _recordings(
        self, ids: list[int], sefer: str | None, skip_existing: bool
    ) -> QuerySet[Recording]:
        if not ids and not sefer:
            raise CommandError("give --recording N (one or more) or --sefer SLUG")
        queryset = Recording.objects.select_related("part__unit__book", "teacher")
        if ids:
            queryset = queryset.filter(pk__in=ids)
        if sefer:
            queryset = queryset.filter(part__unit__book__slug=sefer)
        if skip_existing:
            queryset = queryset.exclude(
                pk__in=Transcript.objects.values("recording_id")
            )
        return queryset.order_by("part__unit__sequence", "part__unit__slug", "id")

    def handle(
        self,
        *args: object,
        recording: list[int],
        sefer: str | None,
        pipeline: str,
        prompt: str,
        limit: int,
        replace: bool,
        skip_existing: bool,
        dry_run: bool,
        **options: object,
    ) -> None:
        rows = list(self._recordings(recording, sefer, skip_existing))
        if limit:
            rows = rows[:limit]
        if not rows:
            raise CommandError("no recording matches")
        seconds = sum(r.duration_seconds or 0 for r in rows)
        if dry_run:
            for row in rows:
                url = playable_url(row.audio, row.audio_url)
                self.stdout.write(f"would transcribe {row.id} {row.part.unit} {url}")
            unknown = sum(1 for r in rows if not r.duration_seconds)
            self.stdout.write(
                f"(dry run) {len(rows)} recordings, {seconds / 3600:.1f} h known"
                f"{f' ({unknown} of unknown length)' if unknown else ''}, "
                f"outside cost about ${estimate_dollars(pipeline, seconds):.2f} "
                f"with {pipeline}"
            )
            return
        try:
            transcriber = transcriber_for(pipeline)
        except NotConfigured as error:
            raise CommandError(str(error)) from error
        done = 0
        for row in rows:
            url = playable_url(row.audio, row.audio_url)
            if not url:
                self.stderr.write(f"skipped {row.id}: no audio")
                continue
            try:
                result = transcriber.transcribe(
                    Job(row.id, url, title=str(row.part.unit), prompt=prompt)
                )
            except NotConfigured as error:
                raise CommandError(str(error)) from error
            stored = store(row, result, replace=replace)
            if stored.transcript is None:
                self.stderr.write(f"skipped {row.id}: {stored.why_not}")
                continue
            done += 1
            self.stdout.write(
                f"transcribed {row.id}: {len(result.lines)} lines ({result.pipeline})"
            )
        self.stdout.write(
            f"{done} transcribed as machine drafts (hidden until reviewed)"
        )
