"""Bulk import of past summaries from a CSV made from the WhatsApp chat export
(content task C-1): columns date, sefer, perek, language, text, source.

A summary is matched by (unit, language, source). One that is published is
never overwritten; the rest are created or updated as drafts (or published,
if asked). Rows that cannot be mapped to a perek on the site are reported.
"""

import csv
import datetime
import io
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from tssite.content.models import Language, PerekSummary, Status
from tssite.content.views import HAR_ETZION, HAR_ETZION_URL, OWN_SOURCE
from tssite.library.api import Unit

COLUMNS = ("date", "sefer", "perek", "language", "text", "source")
NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    kept_published: int = 0
    unmapped: list[str] = field(default_factory=list)


def _source(value: str) -> tuple[str, str]:
    if "etzion" in value.lower() or "שניים" in value:
        return HAR_ETZION, HAR_ETZION_URL
    return (value.strip() or OWN_SOURCE), ""


def _unit(sefer: str, perek: str) -> Unit | None:
    return Unit.objects.filter(
        book__group__corpus__key__in=NACH, book__slug=sefer, slug=perek
    ).first()


def import_csv(text: str, publish: bool = False) -> ImportReport:
    """Import the rows of a CSV; raises ValueError if the header is wrong."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None or not set(COLUMNS) <= set(reader.fieldnames):
        msg = f"the CSV needs the columns: {', '.join(COLUMNS)}"
        raise ValueError(msg)
    report = ImportReport()
    now = timezone.now()
    with transaction.atomic():
        for number, row in enumerate(reader, start=2):
            where = f"row {number}"
            language = (row["language"] or "").strip().lower()
            body = (row["text"] or "").strip()
            try:
                datetime.date.fromisoformat((row["date"] or "").strip())
            except ValueError:
                report.unmapped.append(f"{where}: bad date {row['date']!r}")
                continue
            if language not in Language.values or not body:
                report.unmapped.append(f"{where}: bad language or empty text")
                continue
            unit = _unit(
                (row["sefer"] or "").strip().lower(), (row["perek"] or "").strip()
            )
            if unit is None:
                report.unmapped.append(
                    f"{where}: no perek {row['sefer']} {row['perek']} on the site"
                )
                continue
            source_name, source_url = _source(row["source"] or "")
            existing = PerekSummary.objects.filter(
                unit=unit, language=language, source_name=source_name
            ).first()
            if existing is None:
                PerekSummary.objects.create(
                    unit=unit,
                    language=language,
                    body=body,
                    source_name=source_name,
                    source_url=source_url,
                    status=Status.PUBLISHED if publish else Status.DRAFT,
                    published_at=now if publish else None,
                )
                report.created += 1
            elif existing.status == Status.PUBLISHED:
                report.kept_published += 1
            elif existing.body == body:
                report.unchanged += 1
            else:
                existing.body = body
                existing.save(update_fields=["body", "updated_at"])
                report.updated += 1
    return report
