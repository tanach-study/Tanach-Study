"""Pasuk markers (spec 49, J12): from this moment of a class the teacher is on
this pasuk. The page highlights the pasuk being discussed from the confirmed
markers only.

Suggestions come from the transcript, for a person to confirm in the review
screen (manual first: the tracker note says a class takes a few minutes to tag
by hand):
- a line whose quoted Hebrew the import matched to a pasuk (`verse_ref`, the
  pilot's phrase snap), and
- a line that names the pasuk: "pasuk 11", "verse 11", "פסוק יא", "בפסוק כג".
Repeats of the same pasuk within a minute are dropped.
"""

import re
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction

from tssite.library.api import gematriya
from tssite.media.api import Recording
from tssite.transcripts.models import (
    MarkerStatus,
    PasukMarker,
    Source,
    Transcript,
    TranscriptSegment,
)

REPEAT_MS = 60_000
_MARKS = re.compile(r"[\u0591-\u05C7\u05F3\u05F4'\"״׳`]")
_FINAL = str.maketrans("ךםןףץ", "כמנפצ")
_HEBREW_NUMBERS: dict[str, int] = {
    _MARKS.sub("", gematriya(n)).translate(_FINAL): n for n in range(200, 0, -1)
}
_LATIN = re.compile(
    r"\b(?:(?:perek|chapter)\s+(?P<chapter>\d{1,3})\s*,?\s*)?"
    r"(?:pasuk|passuk|posuk|pasuq|verse)\s+(?P<verse>\d{1,3})\b",
    re.IGNORECASE,
)
_HEBREW = re.compile(
    r"(?:(?:^|\s)ב?פרק\s+(?P<chapter>[א-ת][א-ת'\"׳״]{0,3})\s*,?\s*)?"
    r"(?:^|[\s,.(])[בו]?פסוק(?:ים)?\s+(?P<verse>[א-ת][א-ת'\"׳״]{0,3})(?=$|[\s,.;:)!?])"
)
_REF = re.compile(r"(?P<chapter>\d{1,3}):(?P<verse>\d{1,3})")


@dataclass(frozen=True)
class Suggestion:
    chapter: int
    verse: int
    start_ms: int
    why: str


def hebrew_number(text: str) -> int | None:
    """יא is 11, ט״ו is 15; None for a word that is not a numeral."""
    return _HEBREW_NUMBERS.get(_MARKS.sub("", text).translate(_FINAL))


def recording_chapter(recording: Recording) -> int | None:
    """The perek a recording is on, when its unit is a perek number."""
    slug = recording.part.unit.slug
    return int(slug) if slug.isdecimal() and len(slug) <= 3 else None


def _named(text: str, chapter: int | None) -> tuple[int, int] | None:
    for match in _LATIN.finditer(text):
        verse = int(match["verse"])
        named = int(match["chapter"]) if match["chapter"] else chapter
        if named and 0 < verse <= 200:
            return named, verse
    for match in _HEBREW.finditer(text):
        verse_number = hebrew_number(match["verse"])
        named = hebrew_number(match["chapter"]) if match["chapter"] else chapter
        if named and verse_number:
            return named, verse_number
    return None


def suggest(segments: list[TranscriptSegment], chapter: int | None) -> list[Suggestion]:
    """Where the class reaches each pasuk, from the transcript's lines."""
    found: list[Suggestion] = []
    for segment in segments:
        ref = _REF.match(segment.verse_ref)
        if ref:
            found.append(
                Suggestion(
                    int(ref["chapter"]),
                    int(ref["verse"]),
                    segment.start_ms,
                    "quotes it",
                )
            )
            continue
        named = _named(segment.text, chapter)
        if named:
            found.append(Suggestion(*named, segment.start_ms, "names it"))
    found.sort(key=lambda s: s.start_ms)
    kept: list[Suggestion] = []
    last_seen: dict[tuple[int, int], int] = {}
    for item in found:
        key = (item.chapter, item.verse)
        if key in last_seen and item.start_ms - last_seen[key] < REPEAT_MS:
            last_seen[key] = item.start_ms
            continue
        last_seen[key] = item.start_ms
        kept.append(item)
    return kept


@transaction.atomic
def store_suggestions(transcript: Transcript) -> int:
    """Replace the machine's earlier suggestions for this recording with fresh
    ones; a person's markers and confirmed ones are kept. Returns how many."""
    recording = transcript.recording
    PasukMarker.objects.filter(
        recording=recording, source=Source.AUTO, status=MarkerStatus.SUGGESTED
    ).delete()
    kept = {
        (m.chapter, m.verse) for m in PasukMarker.objects.filter(recording=recording)
    }
    items = [
        s
        for s in suggest(
            list(transcript.segments.order_by("index")), recording_chapter(recording)
        )
        if (s.chapter, s.verse) not in kept
    ]
    PasukMarker.objects.bulk_create(
        PasukMarker(
            recording=recording,
            book=recording.part.unit.book,
            chapter=s.chapter,
            verse=s.verse,
            start_ms=s.start_ms,
            source=Source.AUTO,
            status=MarkerStatus.SUGGESTED,
        )
        for s in items
    )
    return len(items)


def add_marker(
    recording: Recording,
    chapter: int,
    verse: int,
    start_ms: int,
    user: User,
    *,
    confirmed: bool,
) -> PasukMarker:
    """'Mark pasuk here' in the review screen."""
    return PasukMarker.objects.create(
        recording=recording,
        book=recording.part.unit.book,
        chapter=chapter,
        verse=verse,
        start_ms=max(0, start_ms),
        source=Source.MANUAL,
        status=MarkerStatus.CONFIRMED if confirmed else MarkerStatus.SUGGESTED,
        created_by=user,
    )


def confirmed_markers(recording_id: int) -> list[PasukMarker]:
    """What the page may highlight: confirmed markers only, by time."""
    return list(
        PasukMarker.objects.filter(
            recording_id=recording_id, status=MarkerStatus.CONFIRMED
        ).order_by("start_ms", "id")
    )
