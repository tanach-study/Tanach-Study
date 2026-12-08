"""Chapters and the five-line note sheet of a class (spec 49, J38d), and what
the podcast feeds may say about a recording.

Chapters and notes start as drafts and are public only once a transcript
reviewer publishes them (the same rule as transcripts, C-3). The note drafter
sits behind an interface. The only drafter here is `OutlineDrafter`, which
builds the note from the class's chapters and pasuk markers with no AI: an AI
drafter waits for decision D-18.
"""

from dataclasses import dataclass
from typing import Protocol

from django.contrib.auth.models import User
from django.db import transaction

from tssite.media.api import Recording
from tssite.transcripts.models import (
    DraftStatus,
    MarkerStatus,
    PasukMarker,
    RecordingChapter,
    ShiurNote,
    Source,
    Transcript,
    TranscriptStatus,
)

NOTE_LINES = 5


@dataclass(frozen=True)
class ChapterEdit:
    start_ms: int
    title_en: str
    title_he: str = ""
    verse_ref: str = ""


@dataclass(frozen=True)
class FeedExtras:
    """What a podcast item may carry for one recording."""

    transcript: bool
    chapters: bool
    note: str


def chapter_title(chapter: RecordingChapter) -> str:
    """English, with the Hebrew in parentheses: many podcast apps do not
    render right-to-left text well (spec 49)."""
    english = chapter.title_en.strip()
    hebrew = chapter.title_he.strip()
    if english and hebrew:
        return f"{english} ({hebrew})"
    return english or hebrew


def published_chapters(recording_id: int) -> list[RecordingChapter]:
    return list(
        RecordingChapter.objects.filter(
            recording_id=recording_id, status=DraftStatus.PUBLISHED
        ).order_by("start_ms", "id")
    )


def chapters_document(chapters: list[RecordingChapter]) -> dict[str, object]:
    """The Podcasting 2.0 JSON chapters format (version 1.2.0)."""
    return {
        "version": "1.2.0",
        "chapters": [
            {"startTime": round(c.start_ms / 1000, 3), "title": chapter_title(c)}
            for c in chapters
        ],
    }


@transaction.atomic
def replace_chapters(recording: Recording, items: list[ChapterEdit]) -> int:
    """The review screen's chapters, saved as drafts (publishing is a separate
    step for a reviewer)."""
    RecordingChapter.objects.filter(recording=recording).delete()
    RecordingChapter.objects.bulk_create(
        RecordingChapter(
            recording=recording,
            start_ms=max(0, item.start_ms),
            title_en=item.title_en.strip()[:200],
            title_he=item.title_he.strip()[:200],
            verse_ref=item.verse_ref.strip()[:32],
            source=Source.MANUAL,
            status=DraftStatus.DRAFT,
        )
        for item in sorted(items, key=lambda i: i.start_ms)
        if item.title_en.strip() or item.title_he.strip()
    )
    return RecordingChapter.objects.filter(recording=recording).count()


def set_chapters_status(recording: Recording, status: str) -> int:
    return RecordingChapter.objects.filter(recording=recording).update(status=status)


# --- Notes ------------------------------------------------------------------


class NoteDrafter(Protocol):
    name: str

    def draft(self, transcript: Transcript) -> str: ...


class OutlineDrafter:
    """Five lines from what a person already confirmed: the pesukim covered and
    the chapter titles. No AI and no outside call (D-18)."""

    name = "outline"

    def draft(self, transcript: Transcript) -> str:
        recording = transcript.recording
        lines = [f"{recording.part.unit}"]
        markers = list(
            PasukMarker.objects.filter(
                recording=recording, status=MarkerStatus.CONFIRMED
            ).order_by("chapter", "verse")
        )
        if markers:
            first, last = markers[0], markers[-1]
            span = f"{first.chapter}:{first.verse}"
            if (last.chapter, last.verse) != (first.chapter, first.verse):
                span += f"–{last.chapter}:{last.verse}"
            lines.append(f"Pesukim: {span}")
        chapters = RecordingChapter.objects.filter(recording=recording).order_by(
            "start_ms"
        )
        lines += [chapter_title(c) for c in chapters if chapter_title(c)]
        return "\n".join(lines[:NOTE_LINES])


DRAFTERS: dict[str, NoteDrafter] = {"outline": OutlineDrafter()}


def draft_note(
    transcript: Transcript, drafter: NoteDrafter, *, replace: bool = False
) -> ShiurNote | None:
    """Write a draft note; never touches a published one, and an earlier draft
    only with `replace`. Returns None when it left the note alone."""
    note = ShiurNote.objects.filter(recording=transcript.recording).first()
    if note is not None and (note.status == DraftStatus.PUBLISHED or not replace):
        return None
    body = drafter.draft(transcript)
    if note is None:
        note = ShiurNote(recording=transcript.recording)
    note.body = body
    note.drafted_by = drafter.name
    note.status = DraftStatus.DRAFT
    note.reviewed_by = None
    note.save()
    return note


def save_note(recording: Recording, body: str) -> ShiurNote:
    """A person's edit; it goes back to draft until published again."""
    note, _ = ShiurNote.objects.get_or_create(recording=recording)
    lines = [" ".join(line.split()) for line in body.splitlines()]
    note.body = "\n".join(line for line in lines if line)[:4000]
    if not note.drafted_by:
        note.drafted_by = "manual"
    note.status = DraftStatus.DRAFT
    note.reviewed_by = None
    note.save()
    return note


def set_note_status(recording: Recording, status: str, user: User | None) -> bool:
    note = ShiurNote.objects.filter(recording=recording).first()
    if note is None or (status == DraftStatus.PUBLISHED and not note.body.strip()):
        return False
    note.status = status
    note.reviewed_by = user if status == DraftStatus.PUBLISHED else None
    note.save(update_fields=["status", "reviewed_by", "updated_at"])
    return True


# --- Feeds ------------------------------------------------------------------


def feed_extras(recording_ids: list[int]) -> dict[int, FeedExtras]:
    """For each recording that has something published: a transcript, chapters
    or a note. Three queries for the whole feed."""
    with_transcript = set(
        Transcript.objects.filter(
            recording_id__in=recording_ids, status=TranscriptStatus.PUBLISHED
        ).values_list("recording_id", flat=True)
    )
    with_chapters = set(
        RecordingChapter.objects.filter(
            recording_id__in=recording_ids, status=DraftStatus.PUBLISHED
        ).values_list("recording_id", flat=True)
    )
    notes = dict(
        ShiurNote.objects.filter(
            recording_id__in=recording_ids, status=DraftStatus.PUBLISHED
        )
        .exclude(body="")
        .values_list("recording_id", "body")
    )
    return {
        rid: FeedExtras(
            rid in with_transcript, rid in with_chapters, notes.get(rid, "")
        )
        for rid in with_transcript | with_chapters | set(notes)
    }
