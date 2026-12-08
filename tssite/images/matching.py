"""Proposing which picture goes with which pasuk (spec 43). Proposals only.

Four matchers, most trusted first; every one yields *candidates* and `propose` turns
them into `ImageSuggestion` rows (status "suggested"). Nothing here publishes: a
person confirms a suggestion (`suggestions.confirm`) and a picture still needs its own
review before the public sees it.

1. `MarbleMatcher`: links from picture to verse that someone else already made (UBS
   MARBLE, CC BY-SA). Read from a small JSON file (`read_marble_links`); turning
   MARBLE's own XML into that file is not done (its schema was not available).
2. `AcaiMatcher`: a pasuk that names a realia word (גת, גורן...) gets the pictures
   that are already tied to that word elsewhere in the library.
3. `PlaceMatcher`: a pasuk that names a place gets the place's picture (OpenBible
   mentions, spec 44).
4. `AiMatcher`: a ranker that reads the pasuk and our captions and picks up to three
   pictures. It sits behind the `Ranker` protocol and no implementation that calls an
   AI service is included: nothing is called unless staff plug one in and pass
   `--ranker` to `suggest_images`, which refuses to run in CI. A budget guard caps the
   number of calls and prints an estimate first.

A rejected suggestion never comes back: `propose` skips any picture/pasuk pair that was
ever rejected, by any matcher, and any pair that already has a use.
"""

import json
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from tssite.images.importer import find_book
from tssite.images.importers import BadSource, parse_passage
from tssite.images.models import (
    TANACH_CORPORA,
    Image,
    ImageSuggestion,
    ImageUse,
    Place,
    PlaceMention,
)
from tssite.images.starter import names_word, skeleton, starter_words
from tssite.library.api import Book, hebrew_verses

Method = ImageSuggestion.Method

# How far each kind of evidence is trusted (the score a candidate gets)
MARBLE_SCORE = 0.95
ACAI_SCORE = 0.6
PLACE_SCORE = 0.5
MAX_PER_VERSE = 3


@dataclass(frozen=True)
class Candidate:
    image_id: int
    book_id: int
    chapter: int
    verse: int
    score: float
    method: str
    note: str


class Matcher(Protocol):
    method: str

    def candidates(self) -> Iterator[Candidate]: ...


# --- MARBLE ------------------------------------------------------------------


class MarbleLink(BaseModel):
    model_config = ConfigDict(extra="ignore")

    image: str  # the picture's ref in our library
    passage: str  # "Isaiah 5:2" or "Isaiah 5:2-4"
    id: str = ""  # MARBLE's own id, kept in the note


class _MarbleFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    links: list[MarbleLink]


def read_marble_links(path: Path) -> list[MarbleLink]:
    return _MarbleFile.model_validate(json.loads(path.read_text("utf-8"))).links


class MarbleMatcher:
    method = Method.MARBLE.value

    def __init__(self, links: Iterable[MarbleLink]) -> None:
        self.links = list(links)
        self.skipped: list[str] = []

    def candidates(self) -> Iterator[Candidate]:
        for link in self.links:
            image = Image.objects.filter(ref=link.image).first()
            if image is None:
                self.skipped.append(f"{link.image}: not in the library")
                continue
            try:
                name, chapter, start, end = parse_passage(link.passage)
            except BadSource as error:
                self.skipped.append(f"{link.passage}: {error}")
                continue
            book = find_book(name)
            if book is None:
                self.skipped.append(f"{link.passage}: no such book")
                continue
            for verse in range(start, min(end, start + 60) + 1):
                yield Candidate(
                    image.id,
                    book.id,
                    chapter,
                    verse,
                    MARBLE_SCORE,
                    self.method,
                    f"MARBLE {link.id}".strip(),
                )


# --- ACAI realia words -------------------------------------------------------


class AcaiMatcher:
    """Pictures tied to a realia word, for the pesukim that name that word."""

    method = Method.ACAI.value

    def __init__(self, books: Sequence[Book] | None = None) -> None:
        self.books = books

    def candidates(self) -> Iterator[Candidate]:
        words = starter_words()
        by_word: dict[str, set[int]] = {w.word: set() for w in words}
        for image_id, text in (
            ImageUse.objects.exclude(word="")
            .exclude(image__review_status=Image.ReviewStatus.REJECTED)
            .values_list("image_id", "word")
        ):
            tokens = skeleton(text)
            for starter in words:
                if names_word(tokens, starter.word):
                    by_word[starter.word].add(image_id)
        wanted = [w for w in words if by_word[w.word]]
        if not wanted:
            return
        books = self.books
        if books is None:
            books = list(
                Book.objects.filter(group__corpus__key__in=TANACH_CORPORA)
                .select_related("group__corpus")
                .order_by("group__corpus__sequence", "sequence")
            )
        for book in books:
            for chapter in range(1, 151):
                verses = hebrew_verses(book.slug, chapter)
                if not verses:
                    break
                for number, raw in enumerate(verses, start=1):
                    tokens = skeleton(raw)
                    for starter in wanted:
                        if names_word(tokens, starter.word):
                            for image_id in sorted(by_word[starter.word])[
                                :MAX_PER_VERSE
                            ]:
                                yield Candidate(
                                    image_id,
                                    book.id,
                                    chapter,
                                    number,
                                    ACAI_SCORE,
                                    self.method,
                                    f"the word {starter.word} ({starter.english})",
                                )


# --- OpenBible places --------------------------------------------------------


class PlaceMatcher:
    method = Method.OPENBIBLE.value

    def candidates(self) -> Iterator[Candidate]:
        places = Place.objects.exclude(image__isnull=True).filter(confidence__gte=500)
        for place in places:
            for mention in PlaceMention.objects.filter(place=place):
                assert place.image_id is not None
                yield Candidate(
                    place.image_id,
                    mention.book_id,
                    mention.chapter,
                    mention.verse,
                    PLACE_SCORE * place.confidence / 1000 + 0.25,
                    self.method,
                    f"names the place {place.name_en}",
                )


# --- the AI ranker (a protocol only) ----------------------------------------


@dataclass(frozen=True)
class PictureCard:
    """What a ranker is told about one picture."""

    image_id: int
    title: str
    caption: str


@dataclass(frozen=True)
class Ranked:
    image_id: int
    score: float
    reason: str


class Ranker(Protocol):
    """Reads a pasuk and the picture captions and returns up to three matches.

    An implementation that calls an AI service belongs outside this repository's
    defaults: it would read its key from the environment, and be named on the command
    line. `estimate` is in dollars for `calls` calls of about `chars` characters."""

    name: str

    def rank(
        self, verse_text: str, pictures: Sequence[PictureCard]
    ) -> list[Ranked]: ...

    def estimate(self, calls: int, chars: int) -> float: ...


@dataclass
class AiMatcher:
    ranker: Ranker
    verses: list[tuple[Book, int, int]]
    limit: int
    calls: int = field(default=0, init=False)
    method: str = Method.AI.value

    def cards(self) -> list[PictureCard]:
        images = Image.objects.exclude(
            review_status=Image.ReviewStatus.REJECTED
        ).exclude(kind=Image.Kind.AI)
        return [
            PictureCard(i.id, i.title_en or i.title_he, i.description[:200])
            for i in images
        ]

    def candidates(self) -> Iterator[Candidate]:
        pictures = self.cards()
        if not pictures:
            return
        for book, chapter, verse in self.verses:
            if self.calls >= self.limit:
                return
            verses = hebrew_verses(book.slug, chapter)
            if not 1 <= verse <= len(verses):
                continue
            self.calls += 1
            for ranked in self.ranker.rank(verses[verse - 1], pictures)[:3]:
                yield Candidate(
                    ranked.image_id,
                    book.id,
                    chapter,
                    verse,
                    min(max(ranked.score, 0.0), 1.0),
                    self.method,
                    f"{self.ranker.name}: {ranked.reason}"[:512],
                )


# --- turning candidates into suggestions -------------------------------------


@dataclass
class ProposeReport:
    created: int = 0
    already_suggested: int = 0
    rejected_before: int = 0
    already_used: int = 0
    by_method: dict[str, int] = field(default_factory=dict)


def propose(matchers: Sequence[Matcher], *, dry_run: bool = False) -> ProposeReport:
    """Write the matchers' candidates as suggestions (or only count them)."""
    report = ProposeReport()
    rejected = set(
        ImageSuggestion.objects.filter(
            status=ImageSuggestion.Status.REJECTED
        ).values_list("image_id", "book_id", "chapter", "verse")
    )
    used = {
        (image, book, chapter, verse)
        for image, book, chapter, start, end in ImageUse.objects.values_list(
            "image_id", "book_id", "chapter", "verse_start", "verse_end"
        )
        for verse in range(start, min(end, start + 60) + 1)
    }
    seen = set(
        ImageSuggestion.objects.values_list(
            "image_id", "book_id", "chapter", "verse", "method"
        )
    )
    for matcher in matchers:
        for c in matcher.candidates():
            place = (c.image_id, c.book_id, c.chapter, c.verse)
            if place in rejected:
                report.rejected_before += 1
            elif place in used:
                report.already_used += 1
            elif (*place, c.method) in seen:
                report.already_suggested += 1
            else:
                seen.add((*place, c.method))
                report.created += 1
                report.by_method[c.method] = report.by_method.get(c.method, 0) + 1
                if not dry_run:
                    ImageSuggestion.objects.create(
                        image_id=c.image_id,
                        book_id=c.book_id,
                        chapter=c.chapter,
                        verse=c.verse,
                        score=round(c.score, 3),
                        method=c.method,
                        note=c.note[:512],
                    )
    return report
