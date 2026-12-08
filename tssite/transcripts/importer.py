"""Import machine transcripts made elsewhere (the Dec 7 pilot) as hidden drafts.

A file is a JSON object `{"meta": {...}, "segments": [...]}` (the pilot's
`transcripts_fixed/*.json`), a JSON list of them, or JSON Lines (optionally
gzipped), one per line. `meta` needs the audio's address in `url`; `section`
(the book's slug), `perek` or `unit`, `part` and `teacher` let a recording be
found when the address does not match. Each segment has `start` and `end` in
seconds and `text`; `snaps[0].ref` (a quoted pasuk) is kept as `verse_ref`.

Everything imported is `status=machine`: the public sees none of it until a
person reviews and publishes it (C-3). Importing again replaces a machine
draft's lines but never touches a transcript someone has started to review.
"""

import gzip
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.db import transaction
from django.db.models import Q
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tssite.media.api import Recording
from tssite.transcripts.models import (
    Pipeline,
    Transcript,
    TranscriptSegment,
    TranscriptStatus,
)
from tssite.transcripts.text import language_of, search_form


class _Snap(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ref: str = ""


class _Segment(BaseModel):
    model_config = ConfigDict(extra="ignore")
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    text: str
    snaps: list[_Snap] = []
    speaker: str = ""


class _Meta(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = ""
    key: str = ""
    section: str = ""
    book: str = ""
    perek: int | None = None
    unit: str = ""
    part: str = ""
    teacher: str = ""
    model: str = ""
    audio_seconds: float | None = None


class TranscriptFile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    meta: _Meta
    segments: list[_Segment]


@dataclass
class ImportReport:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    segments: int = 0

    def summary(self) -> str:
        return (
            f"{len(self.created)} created, {len(self.updated)} updated, "
            f"{len(self.skipped)} skipped, {self.segments} lines"
        )


def read_files(paths: Iterable[Path]) -> Iterator[tuple[str, object]]:
    """(where, raw JSON) for every transcript in these files and folders."""
    for path in paths:
        if path.is_dir():
            yield from read_files(sorted(p for p in path.iterdir() if _wanted(p)))
            continue
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as handle:
            if ".jsonl" in path.name:
                for n, line in enumerate(handle, 1):
                    if line.strip():
                        yield f"{path.name}:{n}", json.loads(line)
                continue
            raw = json.load(handle)
        if isinstance(raw, list):
            for n, item in enumerate(raw, 1):
                yield f"{path.name}[{n}]", item
        else:
            yield path.name, raw


def _wanted(path: Path) -> bool:
    return path.is_file() and (path.name.endswith((".json", ".jsonl", ".jsonl.gz")))


def _path_of(address: str) -> str:
    """The file part of an audio address, as stored or as on the CDN."""
    if address.startswith(("http://", "https://")):
        address = urlparse(address).path
    return unquote(address).strip().lstrip("/").casefold()


def _teacher_matches(recording: Recording, name: str) -> bool:
    teacher = recording.teacher
    if teacher is None or not name:
        return False
    wanted = name.casefold()
    parts = [p for p in (teacher.fname, teacher.lname) if p]
    return bool(parts) and all(p.casefold() in wanted for p in parts)


def find_recording(meta: _Meta) -> tuple[Recording | None, str]:
    """The recording a transcript belongs to, or (None, why not)."""
    if meta.url:
        path = _path_of(meta.url)
        name = path.rsplit("/", 1)[-1]
        candidates = Recording.objects.filter(
            Q(audio__iendswith=name) | Q(audio_url__iendswith=name)
        ).select_related("teacher")
        exact = [
            r
            for r in candidates
            if path in {_path_of(str(r.audio or "")), _path_of(r.audio_url or "")}
        ]
        if len(exact) == 1:
            return exact[0], ""
        if len(exact) > 1:
            return None, f"{len(exact)} recordings have the audio {path}"
    section = meta.section or meta.book
    unit = meta.unit or (str(meta.perek) if meta.perek is not None else "")
    if not section or not unit:
        return None, "no recording has this audio, and no book and perek to look by"
    rows = list(
        Recording.objects.filter(
            part__unit__book__slug=section,
            part__unit__slug=unit,
            part__slug=meta.part,
        ).select_related("teacher")
    )
    if len(rows) > 1:
        rows = [r for r in rows if _teacher_matches(r, meta.teacher)]
    if len(rows) == 1:
        return rows[0], ""
    if not rows:
        return None, f"no recording of {section} {unit}{meta.part} by {meta.teacher}"
    return None, f"{len(rows)} recordings of {section} {unit}{meta.part}"


def _pipeline(model: str) -> str:
    lowered = model.casefold()
    if "ivrit" in lowered:
        return Pipeline.IVRIT
    if "sofer" in lowered:
        return Pipeline.SOFER
    return Pipeline.WHISPER


def _segment_rows(
    transcript: Transcript, data: TranscriptFile
) -> list[TranscriptSegment]:
    rows: list[TranscriptSegment] = []
    for segment in data.segments:
        text = " ".join(segment.text.split())
        if not text:
            continue
        start = round(segment.start * 1000)
        rows.append(
            TranscriptSegment(
                transcript=transcript,
                index=len(rows),
                start_ms=start,
                end_ms=max(start, round(segment.end * 1000)),
                text=text,
                language=language_of(text),
                speaker=segment.speaker[:100],
                search_text=search_form(text),
                verse_ref=next((s.ref for s in segment.snaps if s.ref), "")[:32],
            )
        )
    return rows


def _mix(rows: list[TranscriptSegment]) -> str:
    found = {r.language for r in rows}
    languages = [lang for lang in ("en", "he") if lang in found or "mixed" in found]
    return "+".join(languages)


def import_transcripts(
    items: Iterable[tuple[str, object]], *, dry_run: bool = False
) -> ImportReport:
    report = ImportReport()
    for where, raw in items:
        try:
            data = TranscriptFile.model_validate(raw)
        except ValidationError as error:
            report.skipped.append(
                (where, f"not a transcript: {error.error_count()} errors")
            )
            continue
        key = "pilot:" + (data.meta.key or _path_of(data.meta.url) or where)
        recording, why = find_recording(data.meta)
        if recording is None:
            report.skipped.append((where, why))
            continue
        existing = Transcript.objects.filter(recording=recording).first()
        if existing is not None and existing.status != TranscriptStatus.MACHINE:
            report.skipped.append((where, f"already {existing.status}; left alone"))
            continue
        if existing is not None and existing.source_key not in (None, key[:200]):
            report.skipped.append((where, "the recording has another machine draft"))
            continue
        if dry_run:
            (report.updated if existing else report.created).append(where)
            report.segments += len(data.segments)
            continue
        with transaction.atomic():
            transcript = existing or Transcript(recording=recording)
            transcript.pipeline = _pipeline(data.meta.model)
            transcript.model_version = data.meta.model[:200]
            transcript.status = TranscriptStatus.MACHINE
            transcript.source_key = key[:200]
            if data.meta.audio_seconds:
                transcript.duration_ms = round(data.meta.audio_seconds * 1000)
            transcript.save()
            transcript.segments.all().delete()
            rows = _segment_rows(transcript, data)
            TranscriptSegment.objects.bulk_create(rows, batch_size=500)
            transcript.language_mix = _mix(rows)
            transcript.save(update_fields=["language_mix", "updated_at"])
        (report.updated if existing else report.created).append(where)
        report.segments += len(rows)
    return report
