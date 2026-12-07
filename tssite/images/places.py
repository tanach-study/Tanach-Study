"""Places on a perek's map, from OpenBible.info's Bible geocoding data (CC BY 4.0).

Data: https://github.com/openbibleinfo/Bible-Geocoding-Data (`data/ancient.jsonl`).
Each line is an ancient place with its verses and one or more identifications (a
modern site, with a score from 0 to 1000 and a position). We keep the best
identification of each place and its verses in the Tanach books of the library.

OpenBible numbers the verses as the English Bible does; the library uses the Hebrew
numbering. `to_hebrew` moves the verses of the books where they differ (Joel,
Malachi, Jonah, Hosea, and the shifted perakim of Samuel, Kings, Isaiah, Jeremiah,
Ezekiel, Daniel, Micah, Nahum, Job, Nehemiah and Chronicles). Tehillim keeps the
English verse numbers (a titled psalm can be off by one or two verses; the perek
is right).
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tssite.images.importer import find_book
from tssite.images.landmap import MapGeometry, build_map
from tssite.images.models import TANACH_CORPORA, Place, PlaceMention
from tssite.images.queries import verse_label
from tssite.library.api import Book, parse_reference

CREDIT = "Place data: OpenBible.info, CC BY 4.0"
CREDIT_URL = "https://www.openbible.info/geo/"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
LIKELY = 500
"""From this score (0 to 1000) a place is drawn on the map; below it, it is listed
as "location uncertain". Our choice of threshold, not OpenBible's."""

OSIS_BOOKS: dict[str, str] = {
    "Josh": "Joshua", "Judg": "Judges", "1Sam": "I Samuel", "2Sam": "II Samuel",
    "1Kgs": "I Kings", "2Kgs": "II Kings", "Isa": "Isaiah", "Jer": "Jeremiah",
    "Ezek": "Ezekiel", "Hos": "Hosea", "Joel": "Joel", "Amos": "Amos",
    "Obad": "Obadiah", "Jonah": "Jonah", "Mic": "Micah", "Nah": "Nahum",
    "Hab": "Habakkuk", "Zeph": "Zephaniah", "Hag": "Haggai", "Zech": "Zechariah",
    "Mal": "Malachi", "Ps": "Psalms", "Prov": "Proverbs", "Job": "Job",
    "Song": "Song of Songs", "Ruth": "Ruth", "Lam": "Lamentations",
    "Eccl": "Ecclesiastes", "Esth": "Esther", "Dan": "Daniel", "Ezra": "Ezra",
    "Neh": "Nehemiah", "1Chr": "I Chronicles", "2Chr": "II Chronicles",
}  # fmt: skip


@dataclass(frozen=True)
class Shift:
    """English chapter `chapter`, verses `first`..`last`, is Hebrew chapter `to_chapter`,
    verse `verse + offset`."""

    chapter: int
    first: int
    last: int
    to_chapter: int
    offset: int


VERSIFICATION: dict[str, tuple[Shift, ...]] = {
    "Joel": (Shift(2, 28, 32, 3, -27), Shift(3, 1, 21, 4, 0)),
    "Mal": (Shift(4, 1, 6, 3, 18),),
    "Jonah": (Shift(1, 17, 17, 2, -16), Shift(2, 1, 10, 2, 1)),
    "Hos": (
        Shift(1, 10, 11, 2, -9), Shift(2, 1, 23, 2, 2), Shift(11, 12, 12, 12, -11),
        Shift(12, 1, 14, 12, 1), Shift(13, 16, 16, 14, -15), Shift(14, 1, 9, 14, 1),
    ),
    "1Sam": (
        Shift(21, 1, 15, 21, 1), Shift(23, 29, 29, 24, -28), Shift(24, 1, 22, 24, 1),
    ),
    "2Sam": (Shift(18, 33, 33, 19, -32), Shift(19, 1, 43, 19, 1)),
    "1Kgs": (Shift(4, 21, 34, 5, -20), Shift(5, 1, 18, 5, 14)),
    "2Kgs": (Shift(11, 21, 21, 12, -20), Shift(12, 1, 21, 12, 1)),
    "Isa": (
        Shift(9, 1, 1, 8, 22), Shift(9, 2, 21, 9, -1),
        Shift(64, 1, 1, 63, 18), Shift(64, 2, 12, 64, -1),
    ),
    "Jer": (Shift(9, 1, 1, 8, 22), Shift(9, 2, 26, 9, -1)),
    "Ezek": (Shift(20, 45, 49, 21, -44), Shift(21, 1, 32, 21, 5)),
    "Dan": (
        Shift(4, 1, 3, 3, 30), Shift(4, 4, 37, 4, -3),
        Shift(5, 31, 31, 6, -30), Shift(6, 1, 28, 6, 1),
    ),
    "Mic": (Shift(5, 1, 1, 4, 13), Shift(5, 2, 15, 5, -1)),
    "Nah": (Shift(1, 15, 15, 2, -14), Shift(2, 1, 13, 2, 1)),
    "Job": (Shift(41, 1, 8, 40, 24), Shift(41, 9, 34, 41, -8)),
    "Neh": (
        Shift(4, 1, 6, 3, 32), Shift(4, 7, 23, 4, -6),
        Shift(9, 38, 38, 10, -37), Shift(10, 1, 39, 10, 1),
    ),
    "1Chr": (Shift(6, 1, 15, 5, 26), Shift(6, 16, 81, 6, -15)),
}  # fmt: skip


def to_hebrew(osis_book: str, chapter: int, verse: int) -> tuple[int, int]:
    """The Hebrew (chapter, verse) of an English-Bible (chapter, verse)."""
    for shift in VERSIFICATION.get(osis_book, ()):
        if shift.chapter == chapter and shift.first <= verse <= shift.last:
            return shift.to_chapter, verse + shift.offset
    return chapter, verse


_OSIS = re.compile(r"^(?P<book>[1-3]?[A-Za-z]+)\.(?P<chapter>\d+)\.(?P<verse>\d+)$")


class _Verse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    osis: str


class _Resolution(BaseModel):
    model_config = ConfigDict(extra="ignore")
    lonlat: str = ""


class _Score(BaseModel):
    model_config = ConfigDict(extra="ignore")
    time_total: int = 0


class _Identification(BaseModel):
    model_config = ConfigDict(extra="ignore")
    score: _Score = Field(default_factory=_Score)
    resolutions: list[_Resolution] = Field(default_factory=list)


class _Ancient(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    friendly_id: str = ""
    url_slug: str = ""
    comment: str = ""
    identifications: list[_Identification] = Field(default_factory=list)
    verses: list[_Verse] = Field(default_factory=list)


@dataclass
class PlaceReport:
    places: int = 0
    mentions: int = 0
    skipped_not_tanach: int = 0
    skipped_unknown_verse: int = 0
    without_position: int = 0
    problems: list[str] = field(default_factory=list)


def _position(record: _Ancient) -> tuple[float | None, float | None, int]:
    """(lat, lon, score) of the best identification that has a position."""
    best: tuple[int, float, float] | None = None
    for ident in record.identifications:
        for resolution in ident.resolutions:
            try:
                lon_text, lat_text = resolution.lonlat.split(",")
                lon, lat = float(lon_text), float(lat_text)
            except ValueError:
                continue
            if best is None or ident.score.time_total > best[0]:
                best = (ident.score.time_total, lat, lon)
            break
    if best is None:
        score = max((i.score.time_total for i in record.identifications), default=0)
        return None, None, score
    return best[1], best[2], best[0]


def short_comment(comment: str) -> str:
    """OpenBible's note on a place, cut down to a few words for a legend: the markup
    is dropped and a long note stops at its first clause."""
    text = re.sub(r"<[^>]*>", "", comment)
    text = re.split(r"[;,:(]", text, maxsplit=1)[0].strip()
    if len(text) > 40:
        text = text[:39].rsplit(" ", 1)[0] + "\u2026"
    return text


def _display_name(record: _Ancient, repeated: bool) -> str:
    name = re.sub(r"\s+\d+$", "", record.friendly_id).strip() or record.url_slug
    note = short_comment(record.comment)
    if repeated and note:
        return f"{name} ({note})"
    return name


def import_places(path: Path, *, dry_run: bool = False) -> PlaceReport:
    """Read OpenBible's `ancient.jsonl`; safe to run again (places are matched on
    their OpenBible id, and their mentions are replaced)."""
    report = PlaceReport()
    records: list[_Ancient] = []
    for number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(_Ancient.model_validate(json.loads(line)))
        except (ValueError, ValidationError) as error:
            report.problems.append(f"line {number}: {error}")
    names: dict[str, int] = {}
    for record in records:
        key = re.sub(r"\s+\d+$", "", record.friendly_id)
        names[key] = names.get(key, 0) + 1
    books: dict[str, Book | None] = {}

    def book_for(osis_book: str) -> Book | None:
        if osis_book not in books:
            english = OSIS_BOOKS.get(osis_book)
            books[osis_book] = find_book(english) if english else None
        return books[osis_book]

    with transaction.atomic():
        for record in records:
            mentions: set[tuple[Book, int, int]] = set()
            for verse in record.verses:
                match = _OSIS.match(verse.osis)
                if not match:
                    report.skipped_unknown_verse += 1
                    continue
                osis_book = match["book"]
                if osis_book not in OSIS_BOOKS:
                    report.skipped_not_tanach += 1
                    continue
                book = book_for(osis_book)
                if book is None:
                    report.skipped_unknown_verse += 1
                    continue
                chapter, number = to_hebrew(
                    osis_book, int(match["chapter"]), int(match["verse"])
                )
                mentions.add((book, chapter, number))
            if not mentions:
                continue
            lat, lon, score = _position(record)
            if lat is None:
                report.without_position += 1
            place, _ = Place.objects.update_or_create(
                slug=record.url_slug or record.id,
                defaults={
                    "name_en": _display_name(
                        record, names[re.sub(r"\s+\d+$", "", record.friendly_id)] > 1
                    ),
                    "lat": lat,
                    "lon": lon,
                    "confidence": min(max(score, 0), 1000),
                    "openbible_id": record.id,
                },
            )
            place.mentions.all().delete()
            PlaceMention.objects.bulk_create(
                [
                    PlaceMention(place=place, book=book, chapter=chapter, verse=number)
                    for book, chapter, number in sorted(
                        mentions, key=lambda m: (m[0].pk, m[1], m[2])
                    )
                ]
            )
            report.places += 1
            report.mentions += len(mentions)
        if dry_run:
            transaction.set_rollback(True)
    return report


def english_name_ok(osis_book: str) -> bool:
    """Whether the library knows the book (used by tests)."""
    english = OSIS_BOOKS.get(osis_book)
    return bool(english and parse_reference(f"{english} 1:1"))


@dataclass(frozen=True)
class LegendItem:
    number: int
    name: str
    verses: str
    confidence: int


@dataclass(frozen=True)
class UncertainItem:
    name: str
    verses: str


@dataclass
class PerekPlaces:
    """What a perek's map section shows."""

    geometry: MapGeometry
    legend: list[LegendItem]
    uncertain: list[UncertainItem]
    credit: str = CREDIT
    credit_url: str = CREDIT_URL
    licence_url: str = LICENCE_URL


def places_for_perek(
    book_slug: str, chapter: int, *, likely: int = LIKELY
) -> PerekPlaces | None:
    """The map of a perek, or None when no place is named in it. Places with a
    position and a score of at least `likely` are drawn and numbered in the order
    of their first pasuk; the rest are listed as "location uncertain"."""
    mentions = PlaceMention.objects.filter(
        book__slug=book_slug,
        book__group__corpus__key__in=TANACH_CORPORA,
        chapter=chapter,
    ).select_related("place")
    by_place: dict[int, tuple[Place, list[int]]] = {}
    for mention in mentions:
        by_place.setdefault(mention.place_id, (mention.place, []))[1].append(
            mention.verse
        )
    if not by_place:
        return None
    ordered = sorted(
        by_place.values(), key=lambda pair: (min(pair[1]), pair[0].name_en)
    )
    drawn = [
        (place, verses)
        for place, verses in ordered
        if place.lat is not None
        and place.lon is not None
        and place.confidence >= likely
    ]
    rest = [pair for pair in ordered if pair not in drawn]
    geometry = build_map([place for place, _ in drawn])
    return PerekPlaces(
        geometry=geometry,
        legend=[
            LegendItem(
                i,
                place.name_en,
                verse_label(chapter, [(v, v) for v in verses]),
                place.confidence,
            )
            for i, (place, verses) in enumerate(drawn, start=1)
        ],
        uncertain=[
            UncertainItem(place.name_en, verse_label(chapter, [(v, v) for v in verses]))
            for place, verses in rest
        ],
    )
