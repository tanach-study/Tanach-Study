from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.library.api import dicta


def nakdan_service() -> dicta.Nakdan:
    """Dicta's Nakdan (a function, so tests can put a fake here)."""
    return dicta.DictaNakdan(settings.DICTA_NAKDAN_URL)


class Command(BaseCommand):
    help = (
        "Add ניקוד to a Hebrew text file we wrote (a summary, an insight) with "
        "Dicta's Nakdan, and write it next to it (or to --out). A staff helper: it "
        "needs DICTA_NAKDAN_URL, set only once Dicta agree to the use (D-24). Check "
        "the result by eye before using it."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("path", type=Path)
        parser.add_argument("--out", type=Path)

    def handle(self, *args: object, **options: object) -> None:
        if not settings.DICTA_NAKDAN_URL:
            raise CommandError("DICTA_NAKDAN_URL is not set (decision D-24)")
        source = Path(str(options["path"]))
        if not source.is_file():
            raise CommandError(f"no file at {source}")
        out_option = options["out"]
        target = (
            Path(str(out_option))
            if out_option
            else source.with_name(f"{source.stem}.nikud{source.suffix}")
        )
        text = source.read_text(encoding="utf-8")
        try:
            pointed = "\n".join(
                nakdan_service().add_niqqud(line) if line.strip() else line
                for line in text.split("\n")
            )
        except dicta.ServiceError as error:
            raise CommandError(str(error)) from error
        target.write_text(pointed, encoding="utf-8")
        self.stdout.write(f"wrote {target}")
