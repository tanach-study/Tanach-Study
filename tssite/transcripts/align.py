"""Word timings for the טעמים readings (spec 50, J11a/J31b; decisions D-33 and
O-9): when each word of a pasuk is read in a reading.

    WordTiming(reading, chapter, verse, word_index, start_ms, end_ms, aligner, checked)

`word_index` counts words the way `text.verse_words` does (and word-follow.js on
the page): split on white space, so a maqaf pair is one word and nothing is cut
inside a letter and its marks; a lone ׀, פ or ס and a bracketed note are not
words.

The table stays empty until an alignment job fills it, and the page serves only
rows a person has marked `checked` (Admin > Word timings > Mark checked). Two
ways in, both writing unchecked rows:
- `manage.py align_teamim --from-json FILE` imports timings made elsewhere (a
  forced aligner on the job host, O-9). The format is in docs/transcripts.md.
- `manage.py align_teamim --aligner stub` spreads the words evenly over the
  reading. Its rows can never be marked checked, so they are never served; it
  exists to try the page and the format end to end.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from django.db import transaction
from pydantic import BaseModel, ConfigDict, Field

from tssite.library.api import BOOKS, texts
from tssite.media.api import TeamimReading
from tssite.transcripts.models import WordTiming
from tssite.transcripts.text import verse_words

STUB_MS_PER_WORD = 450


@dataclass(frozen=True)
class Verse:
    chapter: int
    verse: int
    words: tuple[str, ...]


@dataclass(frozen=True)
class Timing:
    chapter: int
    verse: int
    word_index: int
    start_ms: int
    end_ms: int
    confidence: float | None = None


class Aligner(Protocol):
    name: str

    def align(self, reading: TeamimReading, verses: list[Verse]) -> list[Timing]: ...


def _int(value: str | None) -> int | None:
    return int(value) if value and value.isdecimal() else None


def reading_verses(reading: TeamimReading) -> list[Verse]:
    """The pesukim a reading covers: its perek (Nach), or its part's range
    (a Torah part with start and end on the part)."""
    part = reading.recording.part
    unit = part.unit
    book = next((b for b in BOOKS if b.key == unit.book.slug), None)
    if book is None:
        return []
    chapters = texts.load_teamim_file(book.file).get(book.key)
    if chapters is None:
        return []
    first_chapter = _int(part.start_chapter) or _int(unit.slug)
    if first_chapter is None:
        return []
    last_chapter = _int(part.end_chapter) or first_chapter
    first_verse = _int(part.start_verse) or 1
    last_verse = _int(part.end_verse)
    found: list[Verse] = []
    for chapter in range(first_chapter, min(last_chapter, len(chapters.hebrew)) + 1):
        pesukim = chapters.hebrew[chapter - 1]
        begin = first_verse if chapter == first_chapter else 1
        end = last_verse if chapter == last_chapter and last_verse else len(pesukim)
        for number in range(begin, min(end, len(pesukim)) + 1):
            words = tuple(verse_words(pesukim[number - 1]))
            found.append(Verse(chapter, number, words))
    return found


class StubAligner:
    """Every word the same length of time, one after another. Never served."""

    name = "stub"

    def __init__(self, ms_per_word: int = STUB_MS_PER_WORD) -> None:
        self.ms_per_word = ms_per_word

    def align(self, reading: TeamimReading, verses: list[Verse]) -> list[Timing]:
        timings: list[Timing] = []
        now = 0
        for verse in verses:
            for index in range(len(verse.words)):
                timings.append(
                    Timing(
                        verse.chapter,
                        verse.verse,
                        index,
                        now,
                        now + self.ms_per_word,
                        0.0,
                    )
                )
                now += self.ms_per_word
        return timings


ALIGNERS: dict[str, Aligner] = {"stub": StubAligner()}


class TimingsFile(BaseModel):
    """{"reading": 12, "aligner": "mfa-he", "words": [[chapter, verse,
    word_index, start_ms, end_ms, confidence|null], ...]}"""

    model_config = ConfigDict(extra="forbid")

    reading: int = Field(ge=1)
    aligner: str = Field(min_length=1, max_length=16)
    words: list[tuple[int, int, int, int, int, float | None]]


class TimingsError(ValueError):
    pass


def timings_from_file(data: TimingsFile, verses: list[Verse]) -> list[Timing]:
    """The file's rows, checked against the text: every word must exist in its
    pasuk (by the page's way of counting) and end after it starts."""
    counts = {(v.chapter, v.verse): len(v.words) for v in verses}
    timings: list[Timing] = []
    for n, (chapter, verse, index, start, end, confidence) in enumerate(data.words, 1):
        if (chapter, verse) not in counts:
            raise TimingsError(f"row {n}: {chapter}:{verse} is not in this reading")
        if not 0 <= index < counts[chapter, verse]:
            raise TimingsError(
                f"row {n}: {chapter}:{verse} has {counts[chapter, verse]} words, "
                f"not a word {index}"
            )
        if start < 0 or end <= start:
            raise TimingsError(f"row {n}: the word ends before it starts")
        timings.append(Timing(chapter, verse, index, start, end, confidence))
    return timings


@dataclass(frozen=True)
class Written:
    created: int
    kept_checked: int


@transaction.atomic
def write_timings(
    reading: TeamimReading, timings: Iterable[Timing], aligner: str
) -> Written:
    """Replace the reading's unchecked timings with these. A word a person
    already checked keeps its checked timing."""
    WordTiming.objects.filter(reading=reading, checked=False).delete()
    checked = set(
        WordTiming.objects.filter(reading=reading, checked=True).values_list(
            "chapter", "verse", "word_index"
        )
    )
    book = reading.recording.part.unit.book
    rows = [
        WordTiming(
            reading=reading,
            book=book,
            chapter=t.chapter,
            verse=t.verse,
            word_index=t.word_index,
            start_ms=t.start_ms,
            end_ms=t.end_ms,
            confidence=t.confidence,
            aligner=aligner[:16],
            checked=False,
        )
        for t in timings
        if (t.chapter, t.verse, t.word_index) not in checked
    ]
    WordTiming.objects.bulk_create(rows, batch_size=1000)
    return Written(len(rows), len(checked))


def checked_timings(reading_id: int) -> list[WordTiming]:
    """What the page may use: checked rows only, in reading order."""
    return list(
        WordTiming.objects.filter(reading_id=reading_id, checked=True)
        .exclude(aligner="stub")
        .order_by("start_ms", "chapter", "verse", "word_index")
    )
