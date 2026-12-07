"""Record an AI illustration made outside the site (spec 43, J26d).

    manage.py add_ai_image gideon.png --title "Gideon's winepress" \\
        --prompt "A stone winepress ..." --model "SomeTool v3" --made-on 2026-12-01 \\
        --use "Judges 6:11"

Needs PICTURE_SUGGESTIONS_ENABLED=1. Makes no AI call. The picture is pending and
sensitive: only an Image reviewer can approve it. Decision D-27 (what may be shown)
is open; a title, caption or prompt that touches the Mikdash or a prophet is flagged
for the rav.
"""

import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.images.api import (
    AiPicture,
    BadSource,
    LocalStore,
    add_ai_image,
    default_store,
)


class Command(BaseCommand):
    help = "Record an AI illustration made outside the site (pending, sensitive)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("file", type=Path)
        parser.add_argument("--title", required=True)
        parser.add_argument("--prompt", required=True)
        parser.add_argument("--model", required=True, help="The tool and version")
        parser.add_argument("--made-on", required=True, help="YYYY-MM-DD")
        parser.add_argument("--caption", default="")
        parser.add_argument("--use", action="append", default=[])
        parser.add_argument("--storage-root", type=Path, default=None)

    def handle(
        self,
        *,
        file: Path,
        title: str,
        prompt: str,
        model: str,
        made_on: str,
        caption: str,
        use: list[str],
        storage_root: Path | None,
        **options: object,
    ) -> None:
        if not settings.PICTURE_SUGGESTIONS_ENABLED:
            raise CommandError("AI pictures are off (PICTURE_SUGGESTIONS_ENABLED).")
        try:
            day = datetime.date.fromisoformat(made_on)
        except ValueError as error:
            raise CommandError("--made-on is YYYY-MM-DD") from error
        store = LocalStore(storage_root) if storage_root else default_store()
        try:
            image = add_ai_image(
                AiPicture(file.read_bytes(), title, prompt, model, day, caption),
                store,
                passages=use,
            )
        except BadSource as error:
            raise CommandError(str(error)) from error
        flag = (
            f" Flagged for the rav: {image.rav_flag_note}."
            if image.rav_flag_type
            else ""
        )
        self.stdout.write(f"Recorded {image.ref}; pending, needs a reviewer.{flag}")
