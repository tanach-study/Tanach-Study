from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media.api import TitleSuggester, Video, suggest_links


class Command(BaseCommand):
    help = (
        "Suggest the perek a Nach lecture is about, for a person to confirm in the "
        "admin (/admin/tssite/videolink/?status=suggested). Only suggests; nothing "
        "it writes is shown on the site until confirmed. --dry-run writes nothing."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--provider", choices=["title", "ai"], default="title")
        parser.add_argument(
            "--limit", type=int, default=None, help="most videos to look at"
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self,
        *args: object,
        provider: str,
        limit: int | None,
        dry_run: bool,
        **options: object,
    ) -> None:
        if provider == "ai":
            raise CommandError(
                "No AI provider is built in yet (decision D-18: which provider and"
                " monthly budget). Implement tssite.media.api.Suggester, give it"
                " AI_API_KEY, and register it here. The title provider needs no key."
            )
        suggester = TitleSuggester()
        videos = Video.objects.filter(links__isnull=True).order_by("id")
        self.stdout.write(
            f"{videos.count()} videos have no link; provider {suggester.name};"
            f" estimated cost ${suggester.cost_estimate(videos.count()):.2f}"
        )
        report = suggest_links(videos, suggester, limit=limit, dry_run=dry_run)
        self.stdout.write(report.line())
        if dry_run:
            self.stdout.write("dry run: nothing written")
