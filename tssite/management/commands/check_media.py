import csv
import sys

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media.api import (
    MediaCheck,
    MediaStatus,
    apply_checks,
    check_media_targets,
    collect_targets,
    tally,
)


class Command(BaseCommand):
    help = (
        "HEAD every recording's audio address (rate-limited), mark the ones that "
        "404 as broken (their players show 'This recording is being restored'), "
        "mark the ones that load as ok again, and store each file's size for the "
        "podcast feeds' <enclosure length>. A timeout or a 5xx changes nothing. "
        "Exit code 1 if anything is broken. Use --dry-run to only report "
        "(read-only, like check_media_links). Does not check videos."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--corpus", help="only this corpus (torah, talmud, mishna...)"
        )
        parser.add_argument(
            "--limit", type=int, help="check at most this many addresses"
        )
        parser.add_argument(
            "--rate",
            type=float,
            default=5.0,
            help="requests per second across all workers (default 5)",
        )
        parser.add_argument("--workers", type=int, default=4)
        parser.add_argument("--timeout", type=float, default=10.0)
        parser.add_argument(
            "--recheck-broken",
            action="store_true",
            help="only look again at the ones marked broken (did a re-upload work?)",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="report only; write nothing"
        )
        parser.add_argument(
            "--format", choices=["table", "csv"], default="table", dest="output"
        )

    def handle(
        self,
        *args: object,
        corpus: str | None,
        limit: int | None,
        rate: float,
        workers: int,
        timeout: float,
        recheck_broken: bool,
        dry_run: bool,
        output: str,
        **options: object,
    ) -> None:
        if rate <= 0:
            raise CommandError("--rate must be above 0 (it keeps the CDN safe)")
        statuses = [MediaStatus.BROKEN] if recheck_broken else None
        targets = collect_targets(corpus, limit, statuses)
        self.stderr.write(
            f"checking {len(targets)} addresses at most {rate:g}/s "
            f"(about {len(targets) / rate / 60:.0f} min)"
        )
        checks = check_media_targets(
            targets, timeout=timeout, rate=rate, workers=workers
        )
        restored = 0 if dry_run else apply_checks(checks)
        report = [c for c in checks if c.outcome != "ok"]
        if output == "csv":
            self._csv(report)
        else:
            self._table(report)
        counts = tally(checks, restored)
        self.stderr.write(
            f"checked {counts.checked}, ok {counts.ok}, broken {counts.broken}, "
            f"unreachable {counts.unreachable}, restored {counts.restored}"
            + (" (dry run, nothing written)" if dry_run else "")
        )
        if counts.broken:
            sys.exit(1)

    def _csv(self, report: list[MediaCheck]) -> None:
        writer = csv.writer(self.stdout)
        writer.writerow(
            ["outcome", "http_status", "kind", "id", "what", "url", "error"]
        )
        for c in report:
            writer.writerow(
                [
                    c.outcome,
                    c.http_status or "",
                    c.target.kind,
                    c.target.pk,
                    c.target.label,
                    c.target.url,
                    c.error,
                ]
            )

    def _table(self, report: list[MediaCheck]) -> None:
        for c in report:
            self.stdout.write(
                f"{c.outcome:11} {c.http_status or '-':>4}  {c.target.kind[:9]:9} "
                f"#{c.target.pk:<6} {c.target.url}  {c.error}"
            )
