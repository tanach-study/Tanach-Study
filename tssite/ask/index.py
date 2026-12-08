"""Building what Ask searches: timed transcript segments cut into passages.

A passage is about ASK_CHUNK_SECONDS long (45 s by default), never splits a
segment, and keeps the start and end times so a Listen link opens the class at
the right second. Rebuilding a recording's passages replaces them.

Sources:

* `import_pilot_file`: the 74 pilot transcripts (ivrit.ai Whisper, Dec 2026):
  JSON with `meta` (book, perek, part, teacher, audio url) and `segments`
  (start, end, text in seconds). They are machine drafts, so their passages are
  stored unpublished unless `publish=True` is passed after a person reviewed
  them (C-3).
* Release 7's reviewed transcripts (spec 46, Track B): `index_published_transcripts`
  cuts every published transcript into passages, stored published (a person
  reviewed it) with the transcript's id, so the Listen link can open the
  transcript at that moment (Integration 02).
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from posixpath import basename
from urllib.parse import unquote, urlparse

from django.db import transaction
from pydantic import BaseModel, ConfigDict

from tssite.ask.models import TranscriptChunk
from tssite.ask.normalize import search_text
from tssite.media.api import Recording
from tssite.transcripts.api import published_segments, published_transcripts

DEFAULT_SECONDS = 45


class Segment(BaseModel):
    model_config = ConfigDict(extra="ignore")

    start: float
    end: float
    text: str


class PilotMeta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    book: str
    perek: int | str
    part: str = ""
    teacher: str = ""
    url: str = ""
    language: str = ""


class PilotFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    meta: PilotMeta
    segments: list[Segment]


@dataclass(frozen=True)
class Passage:
    start_ms: int
    end_ms: int
    text: str


def passages(segments: list[Segment], seconds: int = DEFAULT_SECONDS) -> list[Passage]:
    """Join consecutive segments into passages of about `seconds`."""
    out: list[Passage] = []
    texts: list[str] = []
    start: float | None = None
    end = 0.0
    for segment in segments:
        text = " ".join(segment.text.split())
        if not text:
            continue
        if start is None:
            start = segment.start
        texts.append(text)
        end = segment.end
        if end - start >= seconds:
            out.append(Passage(int(start * 1000), int(end * 1000), " ".join(texts)))
            texts, start = [], None
    if texts and start is not None:
        out.append(Passage(int(start * 1000), int(end * 1000), " ".join(texts)))
    return out


@transaction.atomic
def replace_chunks(
    recording_id: int,
    found: list[Passage],
    *,
    source: str,
    transcript_id: int | None = None,
    language: str = "",
    published: bool = False,
) -> int:
    """Replace a recording's passages; returns how many were stored."""
    TranscriptChunk.objects.filter(recording_id=recording_id).delete()
    TranscriptChunk.objects.bulk_create(
        TranscriptChunk(
            recording_id=recording_id,
            transcript_id=transcript_id,
            start_ms=p.start_ms,
            end_ms=p.end_ms,
            text=p.text,
            search_text=search_text(p.text),
            language=language,
            published=published,
            source=source,
        )
        for p in found
    )
    return len(found)


def _audio_name(url: str) -> str:
    return unquote(basename(urlparse(url).path)).lower()


def match_recording(meta: PilotMeta) -> list[Recording]:
    """The recordings a pilot file is of: by the audio file's name, else by
    sefer, perek, part and the teacher's last name. More than one is ambiguous."""
    name = _audio_name(meta.url)
    rows = Recording.objects.select_related("teacher")
    if name:
        by_url = list(
            rows.filter(audio_url__iendswith=name) | rows.filter(audio__iendswith=name)
        )
        if by_url:
            return list({r.pk: r for r in by_url}.values())
    found = rows.filter(
        part__unit__book__slug=meta.book,
        part__unit__slug=str(meta.perek),
        part__slug=meta.part,
    )
    last = meta.teacher.split()[-1].lower() if meta.teacher.split() else ""
    return [
        r for r in found if not last or (r.teacher and r.teacher.lname.lower() == last)
    ]


@dataclass
class IndexReport:
    files: int = 0
    passages: int = 0
    unmatched: list[str] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)


def import_pilot_file(
    path: Path,
    report: IndexReport,
    *,
    seconds: int = DEFAULT_SECONDS,
    publish: bool = False,
    dry_run: bool = False,
) -> None:
    data = PilotFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    found = match_recording(data.meta)
    if not found:
        report.unmatched.append(path.name)
        return
    if len(found) > 1:
        report.ambiguous.append(f"{path.name}: recordings {[r.pk for r in found]}")
        return
    cut = passages(data.segments, seconds)
    report.files += 1
    report.passages += len(cut)
    if not dry_run:
        replace_chunks(
            found[0].pk,
            cut,
            source=f"pilot-json:{path.name}",
            language=data.meta.language,
            published=publish,
        )


def index_published_transcripts(
    report: IndexReport, *, seconds: int = DEFAULT_SECONDS, dry_run: bool = False
) -> None:
    """Rebuild Ask's passages from every published Release 7 transcript. These
    replace any pilot-file passages of the same recording, and are published
    because a person reviewed the transcript before it was published (C-3)."""
    for transcript in published_transcripts():
        lines = published_segments(transcript.recording_id) or []
        cut = passages(
            [
                Segment(start=s.start_ms / 1000, end=s.end_ms / 1000, text=s.text)
                for s in lines
            ],
            seconds,
        )
        report.files += 1
        report.passages += len(cut)
        if not dry_run:
            replace_chunks(
                transcript.recording_id,
                cut,
                source=f"transcript:{transcript.pk}",
                transcript_id=transcript.pk,
                language=transcript.language_mix,
                published=True,
            )


def publish_recording(recording_id: int, published: bool = True) -> int:
    """Mark a recording's passages reviewed (searchable) or hide them again."""
    return TranscriptChunk.objects.filter(recording_id=recording_id).update(
        published=published
    )
