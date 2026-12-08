"""Import of the hand-mapped outside links (Go further) from a CSV.

Columns: resource (the key of an ExternalResource), url, and where it belongs:
sefer and perek (a perek of Nach), sefer alone (a series on the whole sefer),
mishna_ref ("berachot.1", or "berachot.1.2" for one mishna) or daf_ref
("berachot.2"). Optional: title, synopsis, language (en or he), status (draft
unless it says published), sort.

A link is found by (resource, url). One that is already published is never
changed by an import; the rest are created or updated. Rows that cannot be
placed, or whose resource is unknown, are reported and skipped.
"""

import csv
import io
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from tssite.content.models import ExternalLink, ExternalResource, Status
from tssite.library.api import Book, Unit

COLUMNS = ("resource", "url")
NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


@dataclass
class LinkReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    kept_published: int = 0
    problems: list[str] = field(default_factory=list)


def _cell(row: dict[str, str], name: str) -> str:
    return (row.get(name) or "").strip()


def _place(row: dict[str, str]) -> tuple[dict[str, object], str] | str:
    """Where the row's link belongs, as ExternalLink field values, or a reason it cannot."""
    sefer, perek = _cell(row, "sefer"), _cell(row, "perek")
    mishna_ref, daf_ref = _cell(row, "mishna_ref"), _cell(row, "daf_ref")
    given = [bool(sefer), bool(mishna_ref), bool(daf_ref)]
    if sum(given) != 1:
        return "give exactly one of sefer (with perek), mishna_ref, daf_ref"
    if mishna_ref:
        return {"mishna_ref": mishna_ref}, f"mishna_ref={mishna_ref}"
    if daf_ref:
        return {"daf_ref": daf_ref}, f"daf_ref={daf_ref}"
    if perek:
        unit = Unit.objects.filter(
            book__group__corpus__key__in=NACH, book__slug=sefer, slug=perek
        ).first()
        if unit is None:
            return f"no perek {sefer} {perek} on the site"
        return {"unit": unit}, f"unit={unit.pk}"
    book = Book.objects.filter(group__corpus__key__in=NACH, slug=sefer).first()
    if book is None:
        return f"no sefer {sefer} on the site"
    return {"book": book}, f"book={book.pk}"


def import_links(text: str, *, dry_run: bool = False) -> LinkReport:
    """Import the rows of a CSV; raises ValueError if the header is wrong."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None or not set(COLUMNS) <= set(reader.fieldnames):
        msg = f"the CSV needs the columns: {', '.join(COLUMNS)}"
        raise ValueError(msg)
    report = LinkReport()
    resources = {r.key: r for r in ExternalResource.objects.all()}
    now = timezone.now()
    with transaction.atomic():
        for number, row in enumerate(reader, start=2):
            where = f"row {number}"
            resource = resources.get(_cell(row, "resource"))
            url = _cell(row, "url")
            language = _cell(row, "language").lower()
            status = _cell(row, "status").lower() or Status.DRAFT
            if resource is None:
                report.problems.append(
                    f"{where}: unknown resource {_cell(row, 'resource')!r} "
                    "(run seed_external_resources, or add it in the admin)"
                )
                continue
            if not url.startswith("https://"):
                report.problems.append(f"{where}: the url must start with https://")
                continue
            if language not in ("", "en", "he"):
                report.problems.append(f"{where}: language is en or he")
                continue
            if status not in (Status.DRAFT, Status.PUBLISHED):
                report.problems.append(f"{where}: status is draft or published")
                continue
            placed = _place(row)
            if isinstance(placed, str):
                report.problems.append(f"{where}: {placed}")
                continue
            fields, _label = placed
            sort_text = _cell(row, "sort")
            wanted: dict[str, object] = {
                "title": _cell(row, "title"),
                "synopsis": _cell(row, "synopsis"),
                "language": language,
                "status": status,
                "sort": int(sort_text) if sort_text.isdigit() else 0,
            }
            existing = ExternalLink.objects.filter(
                resource=resource, url=url, **fields
            ).first()
            if existing is None:
                report.created += 1
                if not dry_run:
                    ExternalLink.objects.create(
                        resource=resource,
                        url=url,
                        **fields,
                        **wanted,
                        checked_at=now if status == Status.PUBLISHED else None,
                    )
                continue
            if existing.status == Status.PUBLISHED:
                report.kept_published += 1
                continue
            if all(getattr(existing, key) == value for key, value in wanted.items()):
                report.unchanged += 1
                continue
            report.updated += 1
            if not dry_run:
                for key, value in wanted.items():
                    setattr(existing, key, value)
                if status == Status.PUBLISHED:
                    existing.checked_at = now
                existing.save()
    return report
