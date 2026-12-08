from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.transcripts.api import Transcript, store_suggestions


class Command(BaseCommand):
    help = (
        "Suggest pasuk markers from transcripts (spec 49): lines that quote a "
        "pasuk or name one ('pasuk 11', 'פסוק יא'). Suggestions wait for a person "
        "in the review screen; confirmed and hand-made markers are never touched."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--recording", type=int, action="append", default=[])
        parser.add_argument("--sefer", help="a book's slug, e.g. shofetim")

    def handle(
        self, *args: object, recording: list[int], sefer: str | None, **options: object
    ) -> None:
        if not recording and not sefer:
            raise CommandError("give --recording N (one or more) or --sefer SLUG")
        transcripts = Transcript.objects.select_related("recording__part__unit__book")
        if recording:
            transcripts = transcripts.filter(recording_id__in=recording)
        if sefer:
            transcripts = transcripts.filter(recording__part__unit__book__slug=sefer)
        total = 0
        for transcript in transcripts.order_by("recording_id"):
            count = store_suggestions(transcript)
            total += count
            self.stdout.write(f"{transcript.recording_id}: {count} suggested")
        self.stdout.write(f"{total} pasuk markers suggested (waiting for review)")
