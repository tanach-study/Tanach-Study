"""Import one picture from a free source by its web address (spec 41).

    manage.py import_image https://commons.wikimedia.org/wiki/File:Threshing_sledge.jpg \\
        --use "Judges 6:11" --use "Isaiah 5:2-4"

Sources: Wikimedia Commons, the Met (Open Access) and the Library of Congress. The
licence and author come from the source; a non-free licence is refused. The picture
arrives pending (and each use suggested): review it at /admin/tssite/image/review/.
This is a staff tool and makes web requests to the source.
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.images.api import (
    BadSource,
    LocalStore,
    NotFree,
    UrlFetcher,
    credit_line,
    default_store,
    import_from_url,
)


class Command(BaseCommand):
    help = "Import one picture by its Commons, Met or Library of Congress address."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("url")
        parser.add_argument(
            "--use",
            action="append",
            default=[],
            help="A passage the picture illustrates, e.g. 'Judges 6:11'. Repeat for more.",
        )
        parser.add_argument("--storage-root", type=Path, default=None)

    def handle(
        self,
        *,
        url: str,
        use: list[str],
        storage_root: Path | None,
        **options: object,
    ) -> None:
        store = LocalStore(storage_root) if storage_root else default_store()
        try:
            image, created = import_from_url(url, UrlFetcher(), store, passages=use)
        except NotFree as error:
            raise CommandError(f"Refused: {error}") from error
        except BadSource as error:
            raise CommandError(str(error)) from error
        credit = credit_line(image).text
        verb = "Imported" if created else "Already in the library:"
        self.stdout.write(f"{verb} {image.ref} ({credit}); pending review.")
