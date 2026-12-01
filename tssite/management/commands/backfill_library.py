from django.apps import apps
from django.core.management.base import BaseCommand, CommandParser

from tssite.legacy.backfill import backfill


class Command(BaseCommand):
    help = (
        "Copy the legacy Class, Teamim and TalmudStudy rows into the normalized "
        "library and media tables (safe to repeat). --report lists every node whose "
        "legacy rows disagree."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--report", action="store_true", help="list the conflicts")

    def handle(self, *args: object, report: bool, **options: object) -> None:
        result = backfill(apps)
        for label in result.created:
            self.stdout.write(
                f"{label}: {result.created[label]} created, "
                f"{result.updated.get(label, 0)} updated, "
                f"{result.deleted.get(label, 0)} deleted"
            )
        real = [c for c in result.conflicts if not c.cosmetic]
        self.stdout.write(
            f"{len(real)} nodes whose legacy rows disagree "
            f"(and {len(result.conflicts) - len(real)} that differ only by empty vs missing)"
        )
        if report:
            for conflict in real:
                self.stdout.write(
                    f"  {conflict.level} {'/'.join(conflict.key)}: "
                    f"kept {conflict.kept}; other row {conflict.other}"
                )
