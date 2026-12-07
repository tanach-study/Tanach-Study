"""The continuous טעמים reading (spec 35): all of Tanach in order, one reading
per perek, with the gaps where no one has recorded it yet.

The sequence is built from the database each time a page asks (pages are cached
by `db_page`). Nach is one stop per perek. The Torah's classes are by parasha
and part, so the Torah is one stop per recorded part, and the chapters that no
part's reading covers become gaps; a chapter counts as recorded only when every
one of its verses is inside some part with a reading.
"""

from dataclasses import dataclass, replace

from tssite.core.files import file_url
from tssite.core.paths import perek_path
from tssite.library.api import (
    BOOKS,
    BookInfo,
    chapter_count,
    gematriya,
    perek_name,
    verse_count,
)
from tssite.people.api import Teacher, reader_name

from .catalog import NACH_DIVISIONS, lessons, recordings, where
from .lessons import Lesson, TeamimItem
from .programs import tradition_rank
from .torah import TORAH_DIVISION, parasha_path, part_range, to_title_case

SCOPES = ("all", "torah", "neviim", "ketuvim")
SEFER_PREFIX = "sefer:"


@dataclass(frozen=True)
class Reading:
    id: int
    reader: str
    audio_url: str


@dataclass(frozen=True)
class Stop:
    """One step of the reading: a perek (or a part of a parasha) and its
    readings, the Sephardic reader first. No readings: a gap."""

    key: str
    sefer: str
    sefer_title: str
    label: str
    hebrew: str
    url: str
    readings: tuple[Reading, ...] = ()
    # the chapters this stop's readings cover wholly (a gap covers none)
    chapters: tuple[int, ...] = ()

    @property
    def reading(self) -> Reading | None:
        return self.readings[0] if self.readings else None


@dataclass(frozen=True)
class SeferCoverage:
    book: BookInfo
    recorded: tuple[int, ...]
    total: int

    @property
    def missing(self) -> tuple[int, ...]:
        have = set(self.recorded)
        return tuple(n for n in range(1, self.total + 1) if n not in have)


def valid_scope(scope: str) -> str | None:
    """`scope` if it is all, torah, neviim, ketuvim or sefer:<slug of a sefer>."""
    if scope in SCOPES:
        return scope
    if scope.startswith(SEFER_PREFIX) and any(
        b.key == scope[len(SEFER_PREFIX) :] for b in BOOKS
    ):
        return scope
    return None


def books_in(scope: str) -> list[BookInfo]:
    if scope == "all":
        return list(BOOKS)
    if scope.startswith(SEFER_PREFIX):
        return [b for b in BOOKS if b.key == scope[len(SEFER_PREFIX) :]]
    return [b for b in BOOKS if b.scope == scope]


def _number(value: str | None, default: int) -> int:
    return int(value) if value is not None and value.isdigit() else default


def _readings(lesson_list: list[Lesson]) -> tuple[Reading, ...]:
    """The readings of some lessons that have audio, Sephardic readers first (a
    stable sort: the catalog's order holds inside a tradition)."""
    found: list[tuple[Teacher, TeamimItem]] = []
    for lesson in lesson_list:
        for item in lesson.teamim:
            if item.reader is not None and item.audio:
                found.append((item.reader, item))
    found.sort(key=lambda pair: tradition_rank(pair[0]))
    return tuple(
        Reading(
            id=item.id,
            reader=reader_name(r.title, r.fname, r.mname, r.lname),
            audio_url=file_url(item.audio),
        )
        for r, item in found
    )


def _nach_stops(book: BookInfo, by_unit: dict[str, list[Lesson]]) -> list[Stop]:
    stops: list[Stop] = []
    for number in range(1, chapter_count(book) + 1):
        readings = _readings(by_unit.get(str(number), []))
        stops.append(
            Stop(
                key=f"{book.key}/{number}",
                sefer=book.key,
                sefer_title=book.english,
                label=f"{book.english} {number}",
                hebrew=perek_name(book.key, str(number)) or book.hebrew,
                url=perek_path(book.key, str(number)),
                readings=readings,
                chapters=(number,) if readings else (),
            )
        )
    return stops


def _torah_stops(book: BookInfo, found: list[Lesson]) -> list[Stop]:
    """Parts with a reading in order, and a gap for each chapter no reading
    covers wholly."""
    total = chapter_count(book)
    covered: set[tuple[int, int]] = set()
    parts: list[tuple[int, int, Stop]] = []
    by_part: dict[tuple[str, str | None], list[Lesson]] = {}
    for lesson in found:
        by_part.setdefault((lesson.unit, lesson.part), []).append(lesson)
    for group in by_part.values():
        lesson = group[0]
        readings = _readings(group)
        span = part_range(lesson)
        if not readings or span is None or span[0] < 1:
            continue
        first, last, end_verse = span
        last = min(last, total)
        first_verse = _number(lesson.start_verse, 1)
        for chapter in range(first, last + 1):
            begin = first_verse if chapter == first else 1
            finish = (
                end_verse
                if chapter == last and end_verse
                else verse_count(book, chapter)
            )
            covered.update((chapter, v) for v in range(begin, finish + 1))
        parasha = to_title_case(lesson.unit)
        parts.append(
            (
                first,
                _number(lesson.part, 0),
                Stop(
                    key=f"{book.key}/{lesson.unit}/{lesson.part or 1}",
                    sefer=book.key,
                    sefer_title=book.english,
                    label=f"{book.english} · {parasha} · part {lesson.part or 1}"
                    f" ({first}:{first_verse}–{last}"
                    + (f":{end_verse}" if end_verse else "")
                    + ")",
                    hebrew=f"{book.hebrew} {gematriya(first)}"
                    + (f"–{gematriya(last)}" if last != first else ""),
                    url=f"{parasha_path(book.key, lesson.unit)}?part={lesson.part or 1}",
                    readings=readings,
                ),
            )
        )
    whole = tuple(
        c
        for c in range(1, total + 1)
        if all((c, v) in covered for v in range(1, verse_count(book, c) + 1))
    )
    items: list[tuple[int, int, Stop]] = list(parts)
    for number in range(1, total + 1):
        if number in whole:
            continue
        # a chapter that a part covers only in part is still a gap of its own
        items.append(
            (
                number,
                -1,
                Stop(
                    key=f"{book.key}/{number}",
                    sefer=book.key,
                    sefer_title=book.english,
                    label=f"{book.english} {number}",
                    hebrew=f"{book.hebrew} {gematriya(number)}",
                    url=f"/parasha-study/sefarim/{book.key}/",
                ),
            )
        )
    items.sort(key=lambda t: (t[0], t[1]))
    # the chapters wholly recorded go on the first stop that has a reading
    stops = [s for _, _, s in items]
    first_heard = _first_reading(stops)
    return [
        replace(s, chapters=whole) if i == first_heard else s
        for i, s in enumerate(stops)
    ]


def _first_reading(stops: list[Stop]) -> int:
    return next((i for i, s in enumerate(stops) if s.readings), -1)


def teamim_sequence(scope: str = "all") -> list[Stop]:
    """Every stop of the reading in the scope, in order of the Tanach."""
    scope = valid_scope(scope) or "all"
    books = books_in(scope)
    wanted = {b.file for b in books}
    wanted_sections = {b.key for b in books}
    divisions = [d for d in (TORAH_DIVISION, *NACH_DIVISIONS) if d in wanted]
    by_book: dict[str, list[Lesson]] = {}
    if divisions:
        found = lessons(
            where(recordings(), divisions=divisions).filter(
                part__unit__book__slug__in=wanted_sections
            ),
            teamim=True,
        )
        for lesson in found:
            by_book.setdefault(lesson.section, []).append(lesson)
    stops: list[Stop] = []
    for book in books:
        found_here = by_book.get(book.key, [])
        if book.file == TORAH_DIVISION:
            stops += _torah_stops(book, found_here)
        else:
            by_unit: dict[str, list[Lesson]] = {}
            for lesson in found_here:
                by_unit.setdefault(lesson.unit, []).append(lesson)
            stops += _nach_stops(book, by_unit)
    return stops


def coverage() -> list[SeferCoverage]:
    """For every sefer, the chapters that have a reading."""
    sequence = teamim_sequence("all")
    recorded: dict[str, set[int]] = {}
    for stop in sequence:
        recorded.setdefault(stop.sefer, set()).update(stop.chapters)
    return [
        SeferCoverage(
            book=b,
            recorded=tuple(sorted(recorded.get(b.key, ()))),
            total=chapter_count(b),
        )
        for b in BOOKS
    ]
