"""Import a picture set (a JSON file and its image files) into the library.

The input is what the research pass produces: `see-it-shoftim.json` with an
`images` list (credit, licence, flags, `cdn_key`, local `file`) and a `uses`
list (which pasuk each picture illustrates). Importing is safe to repeat:

- pictures are matched on their `id` (`Image.ref`) and updated in place;
- a new picture is always `pending`, whatever the file says, and a new use is
  always `suggested`; a person reviews them in the admin;
- re-importing never undoes a review, except that an approved picture whose
  licence, author, file or sensitivity changed goes back to the queue;
- files already in storage are left alone unless `overwrite` is set.

All problems are found before anything is written; a bad file changes nothing.
"""

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from django.db import transaction

from tssite.images import review
from tssite.images.models import TANACH_CORPORA, Image, ImageUse
from tssite.images.schemas import ImageRecord, PilotFile, UseRecord
from tssite.images.storage import KEY_PREFIX, ImageStore
from tssite.library.api import SEFARIA_BOOKS, Book

STEREOGRAPH_NOTE = "Cropped from stereograph"

# Changing any of these on an approved picture means it must be looked at again
RIGHTS_FIELDS = (
    "cdn_key",
    "author",
    "licence",
    "licence_name",
    "licence_url",
    "attribution",
    "sensitive",
    "rav_flag_type",
)


class ImportProblems(Exception):
    """The file cannot be imported; nothing was changed."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class ImportReport:
    images_created: int = 0
    images_updated: int = 0
    images_sent_back: list[str] = field(default_factory=list)
    uses_created: int = 0
    uses_updated: int = 0
    files_uploaded: int = 0
    files_kept: int = 0
    thumbs_uploaded: int = 0


def thumb_key_for(record: ImageRecord) -> str:
    """Where the small copy goes: `thumbs/` beside the full file."""
    if record.thumb_cdn_key:
        return record.thumb_cdn_key
    key = PurePosixPath(record.cdn_key)
    return str(key.parent / "thumbs" / key.name)


def _book_slug(name: str) -> str:
    names = {english: slug for slug, english in SEFARIA_BOOKS.items()}
    return names.get(name, name.strip().lower())


def _find_book(name: str) -> Book | None:
    return (
        Book.objects.filter(
            slug=_book_slug(name), group__corpus__key__in=TANACH_CORPORA
        )
        .order_by("group__corpus__sequence")
        .first()
    )


def _check(pilot: PilotFile, folder: Path) -> list[str]:
    problems: list[str] = []
    licences = set(Image.Licence.values)
    kinds = set(Image.Kind.values)
    seen: set[str] = set()
    for record in pilot.images:
        where = f"image {record.id}"
        if record.id in seen:
            problems.append(f"{where}: id appears twice")
        seen.add(record.id)
        if not record.cdn_key.startswith(KEY_PREFIX):
            problems.append(f"{where}: cdn_key must start with {KEY_PREFIX}")
        if record.licence not in licences:
            problems.append(f"{where}: unknown licence {record.licence!r}")
        if record.kind not in kinds:
            problems.append(f"{where}: unknown kind {record.kind!r}")
        if not (folder / record.file).is_file():
            problems.append(f"{where}: file {record.file} not found")
        if record.thumb_file and not (folder / record.thumb_file).is_file():
            problems.append(f"{where}: thumb {record.thumb_file} not found")
        if not record.author.strip() and record.licence != Image.Licence.PD:
            problems.append(f"{where}: a {record.licence} picture needs an author")
    book_names: dict[str, bool] = {}
    for use in pilot.uses:
        where = f"use of {use.image} on {use.book} {use.chapter}:{use.verse_start}"
        if use.image not in seen:
            problems.append(f"{where}: no such image")
        if use.verse_end < use.verse_start or use.verse_start < 1 or use.chapter < 1:
            problems.append(f"{where}: bad verse range")
        if use.book not in book_names:
            book_names[use.book] = _find_book(use.book) is not None
        if not book_names[use.book]:
            problems.append(
                f"{where}: no book {use.book!r} in the library "
                "(load the library first; locally: manage.py seed_demo_data)"
            )
    return problems


def _image_values(record: ImageRecord) -> dict[str, object]:
    flag = record.rav_flag
    return {
        "cdn_key": record.cdn_key,
        "width": record.width,
        "height": record.height,
        "title_en": record.title_en,
        "title_he": record.title_he,
        "description": record.description,
        "author": record.author,
        "licence": record.licence,
        "licence_name": record.licence_name,
        "licence_url": record.licence_url,
        "source_name": record.source_name,
        "source_url": record.source_url,
        "file_url": record.file_url,
        "attribution": record.attribution,
        "adaptation_note": STEREOGRAPH_NOTE if record.cropped_from_stereograph else "",
        "rights_note": record.rights_note,
        "kind": record.kind,
        "sensitive": bool(
            record.sensitive or flag is not None or record.kind == Image.Kind.AI
        ),
        "rav_flag_type": flag.type if flag else "",
        "rav_flag_note": flag.note if flag else "",
    }


def _sync_image(record: ImageRecord, thumb_key: str, report: ImportReport) -> Image:
    values = _image_values(record)
    if thumb_key:
        values.update(
            thumb_cdn_key=thumb_key,
            thumb_width=record.thumb_width,
            thumb_height=record.thumb_height,
        )
    image = Image.objects.filter(ref=record.id).first()
    if image is None:
        image = Image.objects.create(ref=record.id, **values)
        report.images_created += 1
        return image
    changed_rights = False
    changed = False
    for name, value in values.items():
        if getattr(image, name) != value:
            changed = True
            changed_rights = changed_rights or name in RIGHTS_FIELDS
            setattr(image, name, value)
    if changed:
        image.save()
        report.images_updated += 1
    if changed_rights and image.review_status == Image.ReviewStatus.APPROVED:
        review.reset_to_pending(
            image, "Sent back by a re-import: credit, licence, file or flag changed."
        )
        report.images_sent_back.append(record.id)
    return image


def _sync_use(
    record: UseRecord, image: Image, book: Book, report: ImportReport
) -> None:
    use, created = ImageUse.objects.get_or_create(
        image=image,
        book=book,
        chapter=record.chapter,
        verse_start=record.verse_start,
        verse_end=record.verse_end,
        defaults={
            "word": record.word,
            "caption_en": record.caption_en,
            "caption_he": record.caption_he,
            "why": record.why,
            "sort": record.sort,
        },
    )
    if created:
        report.uses_created += 1
        return
    wanted = {
        "word": record.word,
        "caption_en": record.caption_en,
        "caption_he": record.caption_he,
        "why": record.why,
        "sort": record.sort,
    }
    if any(getattr(use, name) != value for name, value in wanted.items()):
        for name, value in wanted.items():
            setattr(use, name, value)
        use.save()
        report.uses_updated += 1


def _put_file(
    store: ImageStore, key: str, path: Path, overwrite: bool, report: ImportReport
) -> bool:
    if not overwrite and store.exists(key):
        report.files_kept += 1
        return False
    store.put(key, path.read_bytes())
    report.files_uploaded += 1
    return True


def import_pilot(
    json_path: Path,
    store: ImageStore,
    *,
    overwrite: bool = False,
    dry_run: bool = False,
) -> ImportReport:
    """Import `json_path` and the files beside it; see the module docstring."""
    pilot = PilotFile.model_validate_json(json_path.read_text(encoding="utf-8"))
    folder = json_path.parent
    problems = _check(pilot, folder)
    if problems:
        raise ImportProblems(problems)

    report = ImportReport()
    with transaction.atomic():
        images: dict[str, Image] = {}
        for record in pilot.images:
            thumb_key = ""
            if record.thumb_file:
                thumb_key = thumb_key_for(record)
            images[record.id] = _sync_image(record, thumb_key, report)
        books = {name: _find_book(name) for name in {u.book for u in pilot.uses}}
        for use in pilot.uses:
            book = books[use.book]
            if book is not None:
                _sync_use(use, images[use.image], book, report)
        if dry_run:
            transaction.set_rollback(True)
            return report
        # Files last, so a database error leaves no orphan files behind
        for record in pilot.images:
            _put_file(store, record.cdn_key, folder / record.file, overwrite, report)
            if record.thumb_file and _put_file(
                store,
                thumb_key_for(record),
                folder / record.thumb_file,
                overwrite,
                report,
            ):
                report.thumbs_uploaded += 1
    return report
