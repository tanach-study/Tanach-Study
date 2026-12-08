"""Import one 3D model from Sketchfab (spec 45), free licences only.

    manage.py import_3d https://sketchfab.com/3d-models/<name>-<id> --use "Judges 6:11"

Reads the model's page data from Sketchfab's public Data API (no key), refuses
anything that is not CC0, CC BY or CC BY-SA, copies the model's poster picture to our
CDN, and records the model as a pending `3d-still` picture (each use suggested).
Review it at /admin/tssite/image/review/. A staff tool; it makes web requests.
Nothing shows on the site until THREE_D_ENABLED and SEE_IT_ENABLED are on.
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
    import_model,
)


class Command(BaseCommand):
    help = "Import one Sketchfab 3D model (CC0, CC BY or CC BY-SA only)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("model", help="The model's address or its 32-character id")
        parser.add_argument("--use", action="append", default=[])
        parser.add_argument("--storage-root", type=Path, default=None)

    def handle(
        self,
        *,
        model: str,
        use: list[str],
        storage_root: Path | None,
        **options: object,
    ) -> None:
        store = LocalStore(storage_root) if storage_root else default_store()
        try:
            image, created = import_model(model, UrlFetcher(), store, passages=use)
        except NotFree as error:
            raise CommandError(f"Refused: {error}") from error
        except BadSource as error:
            raise CommandError(str(error)) from error
        verb = "Imported" if created else "Already in the library:"
        self.stdout.write(
            f"{verb} {image.ref} ({credit_line(image).text}); pending review."
        )
