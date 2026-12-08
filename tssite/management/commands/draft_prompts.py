from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.content.api import draft_prompts, provider
from tssite.library.api import Unit

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim", "torah")


class Command(BaseCommand):
    help = (
        "Draft discussion and family Shabbat-table questions for perakim from our "
        "own published summaries (spec 64), through the AI drafting provider "
        "(AI_DRAFTING_PROVIDER, decision D-18). Everything is saved as a draft for "
        "a person to review and publish in the admin; nothing is ever published."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("sefer")
        parser.add_argument("perakim", nargs="*", help="perek numbers; none = all")
        parser.add_argument("--count", type=int, default=3)
        parser.add_argument("--no-family", action="store_true")
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self,
        *args: object,
        sefer: str,
        perakim: list[str],
        count: int,
        no_family: bool,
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
        units = units.order_by("sequence", "id")
        cap = settings.AI_DRAFTING_MAX_PER_RUN
        asked = 0
        for unit in units:
            if asked >= cap:
                self.stderr.write(f"stopped at the cap of {cap} requests per run")
                break
            asked += 1 if no_family else 2
            report = draft_prompts(
                unit,
                drafting,
                family=not no_family,
                count=count,
                dry_run=dry_run,
            )
            line = f"{sefer} {unit.slug}: {report.created} draft(s)"
            if report.skipped:
                line += f" (skipped: {report.skipped})"
            self.stdout.write(line + (" [dry run]" if dry_run else ""))
