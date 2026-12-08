from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.content.api import draft_recap, provider
from tssite.library.api import Unit

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim", "torah")


class Command(BaseCommand):
    help = (
        "Draft the 'What did I learn' recap (three lines) and three flashcards for "
        "perakim from our own published summaries (spec 62), through the AI "
        "drafting provider (AI_DRAFTING_PROVIDER, decision D-18). Everything is "
        "saved as a draft for a person to review and publish in the admin."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("sefer")
        parser.add_argument("perakim", nargs="*", help="perek numbers; none = all")
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self,
        *args: object,
        sefer: str,
        perakim: list[str],
        dry_run: bool,
        **options: object,
    ) -> None:
        drafting = provider()
        if drafting is None:
            msg = (
                "No AI drafting provider is set (AI_DRAFTING_PROVIDER; decision "
                "D-18). Use AI_DRAFTING_PROVIDER=fake to try it offline."
            )
            raise CommandError(msg)
        units = Unit.objects.filter(
            book__slug=sefer, book__group__corpus_id__in=NACH
        ).select_related("book")
        if perakim:
            units = units.filter(slug__in=perakim)
        cap = settings.AI_DRAFTING_MAX_PER_RUN
        asked = 0
        for unit in units.order_by("sequence", "id"):
            if asked >= cap:
                self.stderr.write(f"stopped at the cap of {cap} requests per run")
                break
            asked += 2
            report = draft_recap(unit, drafting, dry_run=dry_run)
            line = f"{sefer} {unit.slug}: {report.created} draft(s)"
            if report.skipped:
                line += f" (skipped: {report.skipped})"
            self.stdout.write(line + (" [dry run]" if dry_run else ""))
