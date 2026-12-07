"""Bulk import of class descriptions and topics from a CSV (content task C-9).

A row names the recording by its id, or by program, sefer, perek, part and
(if the perek has more than one class) teacher; the other columns are
`description` and `topics` (tags separated by commas, semicolons or `|`). A
blank cell leaves what is there alone, so the same file can be imported again
and nothing changes (idempotent). Rows that match no recording, or more than
one, are reported and skipped, never guessed.
"""

import csv
import io
from dataclasses import dataclass, field

from django.db import transaction

from tssite.catalog import teachers
from tssite.catalog.programs import PROGRAM_CORPORA, program_of
from tssite.media.api import Recording, normalize_topics

KEY_COLUMNS = ("recording_id", "program", "sefer", "perek", "part", "teacher")
VALUE_COLUMNS = ("description", "topics")
MAX_DESCRIPTION = 2000


@dataclass
class DescriptionReport:
    updated: int = 0
    unchanged: int = 0
    unmatched: list[str] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)


def _candidates(row: dict[str, str]) -> list[Recording]:
    queryset = Recording.objects.select_related(
        "teacher", "part__unit__book__group__corpus"
    )
    recording_id = (row.get("recording_id") or "").strip()
    if recording_id:
        return (
            list(queryset.filter(pk=int(recording_id)))
            if recording_id.isdigit()
            else []
        )
    program = (row.get("program") or "").strip().lower()
    sefer = (row.get("sefer") or "").strip()
    perek = (row.get("perek") or "").strip()
    if not (program and sefer and perek):
        return []
    corpora = PROGRAM_CORPORA.get(program, (program,))
    queryset = queryset.filter(
        part__unit__book__group__corpus__key__in=corpora,
        part__unit__book__slug=sefer,
        part__unit__slug=perek,
    )
    part = (row.get("part") or "").strip()
    if part:
        queryset = queryset.filter(part__slug=part)
    found = [
        recording
        for recording in queryset
        if program_of(
            recording.part.unit.book.group.corpus.key, recording.part.unit.book.slug
        )
        == program
        or program not in PROGRAM_CORPORA
    ]
    who = (row.get("teacher") or "").strip().lower()
    if who:
        found = [
            r
            for r in found
            if r.teacher is not None
            and who in (teachers.slug_of(r.teacher), r.teacher.lname.lower())
        ]
    return found


def import_descriptions(text: str, dry_run: bool = False) -> DescriptionReport:
    """Apply the rows of a CSV; raises ValueError if the header is wrong."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    names = set(reader.fieldnames or [])
    if not names & set(VALUE_COLUMNS) or not (
        "recording_id" in names or {"program", "sefer", "perek"} <= names
    ):
        msg = (
            "the CSV needs `recording_id` or `program`, `sefer`, `perek` "
            "(and `part`, `teacher` if a perek has several classes), "
            "and `description` and/or `topics`"
        )
        raise ValueError(msg)
    report = DescriptionReport()
    with transaction.atomic():
        for number, row in enumerate(reader, start=2):
            where = f"row {number}"
            found = _candidates({k: (v or "") for k, v in row.items() if k})
            if not found:
                report.unmatched.append(f"{where}: no recording matches")
                continue
            if len(found) > 1:
                ids = ", ".join(str(r.pk) for r in found)
                report.ambiguous.append(
                    f"{where}: {len(found)} recordings match (ids {ids}); add part or teacher"
                )
                continue
            recording = found[0]
            description = " ".join((row.get("description") or "").split())[
                :MAX_DESCRIPTION
            ]
            topics = normalize_topics(row.get("topics") or "")
            changed: list[str] = []
            if description and description != recording.description:
                recording.description = description
                changed.append("description")
            if topics and topics != recording.topics:
                recording.topics = topics
                changed.append("topics")
            if not changed:
                report.unchanged += 1
                continue
            report.updated += 1
            if not dry_run:
                recording.save(update_fields=changed)
        if dry_run:
            transaction.set_rollback(True)
    return report
