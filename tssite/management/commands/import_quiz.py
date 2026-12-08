from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.content.api import QuizImportError, import_quizzes, parse_quizzes


class Command(BaseCommand):
    help = (
        "Import quizzes from a JSON file (one quiz or a list) or a CSV file (one "
        "row per question; rows with the same title make one quiz), spec 63. "
        "Kinds: mc, order, who_said (map waits on spec 44). Every problem is "
        "listed and nothing is saved if there is one. Quizzes are saved as "
        "drafts for a person to review and publish (C-15, D-26)."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("path")
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self, *args: object, path: str, dry_run: bool, **options: object
    ) -> None:
        file = Path(path)
        if not file.is_file():
            raise CommandError(f"no file {path}")
        try:
            quizzes = parse_quizzes(file.read_text(encoding="utf-8"), file.name)
            report = import_quizzes(quizzes, dry_run=dry_run)
        except QuizImportError as error:
            raise CommandError(f"nothing imported:\n{error}") from error
        self.stdout.write(
            f"{report.quizzes} quiz(zes), {report.questions} question(s) as drafts"
            + (" [dry run]" if dry_run else "")
        )
