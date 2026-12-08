from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.transcripts.api import DRAFTERS, Transcript, draft_note


class Command(BaseCommand):
    help = (
        "Draft the five-line note sheet of classes (spec 49). --drafter outline "
        "(the only one) builds it from the chapters and confirmed pasuk markers, "
        "with no AI: an AI drafter waits for decision D-18. Notes stay drafts until "
        "a reviewer publishes them; a published note is never changed."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--recording", type=int, action="append", default=[])
        parser.add_argument("--sefer", help="a book's slug, e.g. shofetim")
        parser.add_argument("--drafter", choices=sorted(DRAFTERS), default="outline")
        parser.add_argument(
            "--replace", action="store_true", help="redo an earlier draft"
        )

    def handle(
        self,
        *args: object,
        recording: list[int],
        sefer: str | None,
        drafter: str,
        replace: bool,
        **options: object,
    ) -> None:
        if not recording and not sefer:
            raise CommandError("give --recording N (one or more) or --sefer SLUG")
        transcripts = Transcript.objects.select_related("recording__part__unit__book")
        if recording:
            transcripts = transcripts.filter(recording_id__in=recording)
        if sefer:
            transcripts = transcripts.filter(recording__part__unit__book__slug=sefer)
        done = 0
        for transcript in transcripts.order_by("recording_id"):
            note = draft_note(transcript, DRAFTERS[drafter], replace=replace)
            if note is None:
                self.stdout.write(f"{transcript.recording_id}: left alone")
                continue
            done += 1
            self.stdout.write(f"{transcript.recording_id}: drafted")
        self.stdout.write(f"{done} notes drafted ({drafter}); publish them in review")
