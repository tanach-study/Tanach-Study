"""Bulk import of sefer introductions from a JSON file (spec 31).

Each record is matched by (book, language). Records are created or updated as
drafts unless ``publish`` is set; a published intro is never overwritten
without ``publish``. Unknown books, bad languages and invalid map URLs are
reported and skipped. The same file can be imported again: unchanged rows are
skipped. ``dry_run`` reports what would happen and writes nothing.

The JSON is an object with an ``intros`` array (or a bare array). Each item
needs ``book`` (the library slug) and ``language`` (``en`` or ``he``). Optional
fields are ``summary``, ``body``, ``timeline``, ``key_people`` and ``map_url``.
A ``status`` or ``published_at`` in the file is ignored: the command keeps
drafts unless ``--publish`` is passed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import cast

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.utils import timezone

from tssite.content.models import BookIntro, Language, Status
from tssite.library.api import Book

CONTENT_FIELDS = ("summary", "body", "timeline", "key_people", "map_url")


@dataclass
class IntroImportReport:
    created: int = 0
    updated: int = 0
    skipped: int = 0
    skipped_lines: list[str] = field(default_factory=list)

    def skip(self, line: str) -> None:
        self.skipped += 1
        self.skipped_lines.append(line)


def import_book_intros(
    text: str, *, publish: bool = False, dry_run: bool = False
) -> IntroImportReport:
    """Import the intros in ``text``. Raises ValueError if the JSON is unusable."""
    rows = _rows(text)
    report = IntroImportReport()
    seen: set[tuple[int, str]] = set()
    if dry_run:
        _apply(rows, report, seen, publish=publish, write=False)
        return report
    with transaction.atomic():
        _apply(rows, report, seen, publish=publish, write=True)
    return report


def _rows(text: str) -> list[object]:
    try:
        data: object = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON: {error}") from error
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        intros = data.get("intros")
        if isinstance(intros, list):
            return intros
        raise ValueError("the JSON needs an 'intros' array")
    raise ValueError("the JSON must be an object with an 'intros' array, or a list")


def _apply(
    rows: list[object],
    report: IntroImportReport,
    seen: set[tuple[int, str]],
    *,
    publish: bool,
    write: bool,
) -> None:
    for number, raw in enumerate(rows, start=1):
        where = f"item {number}"
        if not isinstance(raw, dict):
            report.skip(f"{where}: not an object")
            continue
        row = cast("dict[str, object]", raw)
        _apply_row(where, row, report, seen, publish=publish, write=write)


def _apply_row(
    where: str,
    row: dict[str, object],
    report: IntroImportReport,
    seen: set[tuple[int, str]],
    *,
    publish: bool,
    write: bool,
) -> None:
    try:
        book_slug = _required(row, "book")
        language = _required(row, "language").lower()
        fields = {name: _optional(row, name) for name in CONTENT_FIELDS}
    except ValueError as error:
        report.skip(f"{where}: {error}")
        return
    if language not in Language.values:
        report.skip(f"{where}: bad language {language!r}")
        return
    map_url = _map_url(fields["map_url"])
    if map_url is None:
        report.skip(f"{where}: invalid map_url {fields['map_url']!r}")
        return
    fields["map_url"] = map_url
    books = list(Book.objects.filter(slug=book_slug))
    if not books:
        report.skip(f"{where}: no book {book_slug!r} in the library")
        return
    if len(books) > 1:
        report.skip(f"{where}: several books named {book_slug!r}")
        return
    book = books[0]
    key = (book.pk, language)
    if key in seen:
        report.skip(f"{where}: duplicate {book_slug} ({language}) in the file")
        return
    seen.add(key)
    label = f"{where}: {book_slug} ({language})"
    status = Status.PUBLISHED if publish else Status.DRAFT
    existing = BookIntro.objects.filter(book=book, language=language).first()
    if existing is not None and existing.status == Status.PUBLISHED and not publish:
        report.skip(f"{label}: kept published")
        return
    published_at = _published_at(existing, publish=publish)
    if existing is not None and _same(existing, fields, status, published_at):
        report.skip(f"{label}: unchanged")
        return
    if not write:
        if existing is None:
            report.created += 1
        else:
            report.updated += 1
        return
    if existing is None:
        BookIntro.objects.create(
            book=book,
            language=language,
            status=status,
            published_at=published_at,
            **fields,
        )
        report.created += 1
        return
    for name, value in fields.items():
        setattr(existing, name, value)
    existing.status = status
    existing.published_at = published_at
    existing.save(update_fields=[*CONTENT_FIELDS, "status", "published_at"])
    report.updated += 1


def _same(
    existing: BookIntro,
    fields: dict[str, str],
    status: str,
    published_at: datetime | None,
) -> bool:
    if existing.status != status or existing.published_at != published_at:
        return False
    return all(getattr(existing, name) == value for name, value in fields.items())


def _published_at(existing: BookIntro | None, *, publish: bool) -> datetime | None:
    if not publish:
        return None
    if existing is not None and existing.published_at is not None:
        return existing.published_at
    return timezone.now()


def _required(row: dict[str, object], key: str) -> str:
    value = row.get(key, "")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty {key}")
    return value.strip()


def _optional(row: dict[str, object], key: str) -> str:
    if key not in row or row[key] is None:
        return ""
    value = row[key]
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _map_url(value: str) -> str | None:
    url = value.strip()
    if not url:
        return ""
    try:
        URLValidator()(url)
    except ValidationError:
        return None
    return url
