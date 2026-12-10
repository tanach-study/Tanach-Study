from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media import api as media

PARTS_FILES = ["mishna_parts.json", "talmud_parts.json"]


class Command(BaseCommand):
    help = (
        "Report recordings whose audio or video link does not load (read-only). "
        "Exits 1 if any link is broken, unreachable or missing."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--corpus", help="only this corpus (talmud, mishna...)")
        parser.add_argument("--limit", type=int, help="check at most this many")
        parser.add_argument("--timeout", type=float, default=10.0)
        parser.add_argument("--workers", type=int, default=8)
        parser.add_argument("--format", choices=["table", "csv"], default="table")
        parser.add_argument(
            "--only-broken",
            action="store_true",
            default=True,
            help="list only the links that fail (the default)",
        )
        parser.add_argument(
            "--all", dest="only_broken", action="store_false", help="list every link"
        )
        parser.add_argument(
            "--include-parts-json",
            action="store_true",
            help="also check the links in web/data/mishna_parts.json and talmud_parts.json",
        )
        parser.add_argument("--site-url", default="https://tanachstudy.com")

    def handle(
        self,
        *args: object,
        corpus: str | None,
        limit: int | None,
        timeout: float,
        workers: int,
        format: str,
        only_broken: bool,
        include_parts_json: bool,
        site_url: str,
        **options: object,
    ) -> None:
        if workers < 1 or workers > 32:
            raise CommandError("--workers must be between 1 and 32")
        targets = media.recording_targets(corpus, limit)
        if include_parts_json:
            data = Path(settings.BASE_DIR) / "web" / "data"
            targets += media.parts_json_targets(
                [data / name for name in PARTS_FILES], site_url
            )
        results = media.check_targets(targets, timeout=timeout, workers=workers)
        shown = [r for r in results if not r.ok] if only_broken else results
        render = media.as_csv if format == "csv" else media.as_table
        self.stdout.write(render(shown), ending="")
        summary = media.summarize(results)
        self.stderr.write(media.summary_line(summary))
        if summary.broken or summary.missing:
            raise SystemExit(1)
