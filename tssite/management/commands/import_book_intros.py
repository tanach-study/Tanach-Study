from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.content.api import import_book_intros


class Command(BaseCommand):
    help = (
        "Import sefer introductions from a JSON file with an intros array "
        "(book, language, summary, body, timeline, key_people, map_url). "
        "Matched by book and language. Imported as drafts unless --publish; "
        "a published intro is never overwritten without --publish. --dry-run "
        "reports what would be created, updated or skipped and writes nothing."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("json", type=Path)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--publish", action="store_true")

    def handle(
        self,
        *args: object,
        json: Path,
        dry_run: bool,
        publish: bool,
        **options: object,
    ) -> None:
        try:
            report = import_book_intros(
                json.read_text(encoding="utf-8"),
                publish=publish,
                dry_run=dry_run,
            )
        except (OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        verb_create = "would create" if dry_run else "created"
        verb_update = "would update" if dry_run else "updated"
        verb_skip = "would skip" if dry_run else "skipped"
        self.stdout.write(
            f"{verb_create} {report.created}; {verb_update} {report.updated}; "
            f"{verb_skip} {report.skipped}"
        )
        for line in report.skipped_lines:
            self.stderr.write(line)
