"""A learner's own notes and highlights on the text of a perek (spec 56).

Plain functions over `Note` and `Highlight`; the views in web/views/notes.py call
them. Every function takes the learner and only ever reads or writes that
learner's rows, so one learner never sees another's notes.

A passage is (book, chapter, verse_start..verse_end) and, optionally, word
indexes: the 0-based index of the first word in `verse_start` and of the last
word in `verse_end`, counted on the Hebrew text: a word is a run of characters between spaces that
has a Hebrew letter in it (so a paseq ׀ on its own is not a word, and words
joined by a maqaf are one), the same rule notes.js uses. Both null means whole
verses.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from tssite.library.api import Book
from tssite.media.api import Recording
from tssite.progress.models import Highlight, HighlightColour, Note

# Nach first: a perek page's address names a sefer of Nach; the Torah books are
# found too for a later Chumash page.
TEXT_CORPORA = (
    "neviim_rishonim",
    "neviim_aharonim",
    "tere_assar",
    "ketuvim",
    "torah",
)
MAX_NOTE_CHARS = 5000
# A generous cap that stops a runaway script, not a learner
MAX_NOTES_PER_USER = 5000
MAX_HIGHLIGHTS_PER_USER = 20000
MAX_VERSE = 200
COLOURS = tuple(c.value for c in HighlightColour)
# "To the end of the verse": larger than any verse's word count
WHOLE_VERSE_END = 999


@dataclass(frozen=True)
class Passage:
    chapter: int
    verse_start: int
    verse_end: int
    word_start: int | None = None
    word_end: int | None = None

    def valid(self) -> bool:
        if not (1 <= self.chapter <= MAX_VERSE):
            return False
        if not (1 <= self.verse_start <= self.verse_end <= MAX_VERSE):
            return False
        if (self.word_start is None) != (self.word_end is None):
            return False
        return not (
            self.word_start is not None
            and self.word_end is not None
            and self.verse_start == self.verse_end
            and self.word_start > self.word_end
        )


@dataclass(frozen=True)
class NoteView:
    id: int
    sefer: str
    chapter: int
    verse_start: int
    verse_end: int
    word_start: int | None
    word_end: int | None
    body: str
    recording_id: int | None
    at_ms: int | None
    created_at: str
    updated_at: str

    @property
    def is_bookmark(self) -> bool:
        return not self.body.strip()

    @property
    def at_seconds(self) -> int | None:
        return None if self.at_ms is None else self.at_ms // 1000

    def as_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "sefer": self.sefer,
            "chapter": self.chapter,
            "verse_start": self.verse_start,
            "verse_end": self.verse_end,
            "word_start": self.word_start,
            "word_end": self.word_end,
            "body": self.body,
            "recording": self.recording_id,
            "at_ms": self.at_ms,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class HighlightView:
    id: int
    chapter: int
    verse: int
    word_start: int | None
    word_end: int | None
    colour: str

    def as_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "chapter": self.chapter,
            "verse": self.verse,
            "word_start": self.word_start,
            "word_end": self.word_end,
            "colour": self.colour,
        }


def book_for(sefer: str) -> Book | None:
    """The library book a perek page's sefer slug names (Nach before Torah)."""
    found = {
        b.group.corpus_id: b
        for b in Book.objects.filter(
            slug=sefer, group__corpus_id__in=TEXT_CORPORA
        ).select_related("group")
    }
    for corpus in TEXT_CORPORA:
        if corpus in found:
            return found[corpus]
    return None


def _note_view(note: Note) -> NoteView:
    return NoteView(
        id=note.pk,
        sefer=note.book.slug,
        chapter=note.chapter,
        verse_start=note.verse_start,
        verse_end=note.verse_end,
        word_start=note.word_start,
        word_end=note.word_end,
        body=note.body,
        recording_id=note.recording_id,
        at_ms=note.at_ms,
        created_at=note.created_at.isoformat(),
        updated_at=note.updated_at.isoformat(),
    )


def _highlight_view(row: Highlight) -> HighlightView:
    return HighlightView(
        id=row.pk,
        chapter=row.chapter,
        verse=row.verse,
        word_start=row.word_start,
        word_end=row.word_end,
        colour=row.colour,
    )


def notes_for(user: User, book: Book, chapter: int) -> list[NoteView]:
    rows = Note.objects.filter(user=user, book=book, chapter=chapter).select_related(
        "book"
    )
    return [_note_view(n) for n in rows]


def highlights_for(user: User, book: Book, chapter: int) -> list[HighlightView]:
    rows = Highlight.objects.filter(user=user, book=book, chapter=chapter)
    return [_highlight_view(h) for h in rows]


def save_note(
    user: User,
    book: Book,
    passage: Passage,
    body: str,
    *,
    note_id: int | None = None,
    recording_id: int | None = None,
    at_ms: int | None = None,
) -> NoteView | None:
    """Add a note, or change the learner's own note `note_id`. None if the
    passage is not valid, the note is not theirs, or they are at the cap."""
    if not passage.valid() or len(body) > MAX_NOTE_CHARS:
        return None
    if (
        recording_id is not None
        and not Recording.objects.filter(pk=recording_id).exists()
    ):
        recording_id = None
    if recording_id is None:
        at_ms = None
    now = timezone.now()
    if note_id is not None:
        note = Note.objects.filter(user=user, pk=note_id).first()
        if note is None:
            return None
    else:
        if Note.objects.filter(user=user).count() >= MAX_NOTES_PER_USER:
            return None
        note = Note(user=user, created_at=now)
    note.book = book
    note.chapter = passage.chapter
    note.verse_start = passage.verse_start
    note.verse_end = passage.verse_end
    note.word_start = passage.word_start
    note.word_end = passage.word_end
    note.body = body
    note.recording_id = recording_id
    note.at_ms = at_ms
    note.updated_at = now
    note.save()
    return _note_view(note)


def delete_note(user: User, note_id: int) -> bool:
    deleted, _ = Note.objects.filter(user=user, pk=note_id).delete()
    return deleted > 0


def save_highlight(
    user: User, book: Book, passage: Passage, colour: str
) -> list[HighlightView] | None:
    """Highlight a passage: one row per verse (the first from `word_start`, the
    last up to `word_end`, those between whole). None if it is not valid."""
    if not passage.valid() or colour not in COLOURS:
        return None
    verses = range(passage.verse_start, passage.verse_end + 1)
    if Highlight.objects.filter(user=user).count() + len(verses) > (
        MAX_HIGHLIGHTS_PER_USER
    ):
        return None
    rows: list[Highlight] = []
    for verse in verses:
        start = passage.word_start if verse == passage.verse_start else None
        end = passage.word_end if verse == passage.verse_end else None
        if passage.word_start is not None and (start is None) != (end is None):
            # a verse cut on one side only: from the word to the end, or the
            # start to the word
            start = 0 if start is None else start
            end = WHOLE_VERSE_END if end is None else end
        rows.append(
            Highlight(
                user=user,
                book=book,
                chapter=passage.chapter,
                verse=verse,
                word_start=start,
                word_end=end,
                colour=colour,
            )
        )
    with transaction.atomic():
        created = Highlight.objects.bulk_create(rows)
    return [_highlight_view(h) for h in created]


def delete_highlight(user: User, highlight_id: int) -> bool:
    deleted, _ = Highlight.objects.filter(user=user, pk=highlight_id).delete()
    return deleted > 0


@dataclass(frozen=True)
class BookNotes:
    sefer: str
    title: str
    notes: tuple[NoteView, ...]


def all_notes(user: User) -> list[BookNotes]:
    """Every note of the learner, by sefer in Tanach order, then by place."""
    rows = (
        Note.objects.filter(user=user)
        .select_related("book", "book__group", "book__group__corpus")
        .order_by(
            "book__group__corpus__sequence",
            "book__group__sequence",
            "book__sequence",
            "book_id",
            "chapter",
            "verse_start",
            "id",
        )
    )
    grouped: dict[int, list[Note]] = {}
    books: dict[int, Book] = {}
    for note in rows:
        grouped.setdefault(note.book_id, []).append(note)
        books[note.book_id] = note.book
    return [
        BookNotes(
            sefer=books[book_id].slug,
            title=books[book_id].title or books[book_id].slug.replace("-", " ").title(),
            notes=tuple(_note_view(n) for n in notes),
        )
        for book_id, notes in grouped.items()
    ]


def note_count(user: User) -> int:
    return Note.objects.filter(user=user).count()


_HEBREW_LETTER = re.compile(r"[\u05d0-\u05ea]")


def hebrew_words(text: str) -> list[str]:
    """The words of a verse as word indexes count them."""
    return [w for w in text.split() if _HEBREW_LETTER.search(w)]


def marked_words(
    text: str, highlights: Iterable[HighlightView]
) -> list[tuple[str, str]]:
    """The verse's tokens (split on spaces), each with the colour of the
    highlight that covers it ("" for none). Tokens that are not words (a paseq)
    take the colour of the word before them."""
    ranges = [
        (
            h.word_start if h.word_start is not None else 0,
            h.word_end if h.word_end is not None else WHOLE_VERSE_END,
            h.colour,
        )
        for h in highlights
    ]
    out: list[tuple[str, str]] = []
    index = -1
    colour = ""
    for token in text.split():
        if _HEBREW_LETTER.search(token):
            index += 1
            colour = next((c for a, b, c in ranges if a <= index <= b), "")
        out.append((token, colour if index >= 0 else ""))
    return out


def by_verse(notes: Iterable[NoteView]) -> dict[int, list[NoteView]]:
    """Notes keyed by the verse they end on (where print puts them)."""
    out: dict[int, list[NoteView]] = {}
    for note in notes:
        out.setdefault(note.verse_end, []).append(note)
    return out
