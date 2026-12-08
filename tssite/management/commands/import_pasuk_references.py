"""Index a work by pasuk from Sefaria's links (spec 80, J27d): 'this pasuk is
discussed in Covenant and Conversation, Vayeshev'. Link only.

    uv run python manage.py import_pasuk_references bereshit 37 \
        --collection "Covenant and Conversation" --author "Rabbi Jonathan Sacks"

Reads Sefaria only with PASUK_REFERENCES_FETCH_ENABLED on. Rows load as drafts
unless --publish; staff check them in admin.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.content.api import import_references
from tssite.library.api import Unit, dicta


class Command(BaseCommand):
    help = "Index a work by pasuk from Sefaria's links (link only)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("sefer")
        parser.add_argument("chapters", nargs="+", type=int)
        parser.add_argument("--collection", default="Covenant and Conversation")
        parser.add_argument("--author", default="")
        parser.add_argument("--note", default="")
        parser.add_argument("--publish", action="store_true")

    def handle(self, *args: object, **options: object) -> None:
        if not settings.PASUK_REFERENCES_FETCH_ENABLED:
            raise CommandError("PASUK_REFERENCES_FETCH_ENABLED is off")
        sefer = str(options["sefer"])
        chapters = options["chapters"]
        if not isinstance(chapters, list):
            raise CommandError("give one or more chapters")
        links = dicta.SefariaWorkLinks()
        for chapter in chapters:
            unit = Unit.objects.filter(book__slug=sefer, slug=str(chapter)).first()
            if unit is None:
                self.stdout.write(f"{sefer} {chapter}: no such perek here, skipped")
                continue
            added = import_references(
                unit,
                sefer,
                int(chapter),
                str(options["collection"]),
                {"author": str(options["author"]), "note": str(options["note"])},
                links,
                publish=bool(options["publish"]),
            )
            self.stdout.write(f"{sefer} {chapter}: {added} new")
