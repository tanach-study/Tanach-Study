"""Queries behind the public pages.

These reproduce how gatsby-node.js grouped and ordered the data from /all, but
only fetch the rows a page needs.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from django.db.models import Prefetch, Q, QuerySet

from tssite.catalog.lessons import (
    Lesson,
    TalmudLesson,
    lesson_of,
    talmud_lesson_of,
)
from tssite.catalog.programs import tradition_rank
from tssite.core.paths import perek_path
from tssite.library.api import Book
from tssite.media.api import Recording, TeamimReading
from tssite.people.api import display_name, teacher_slug

NACH_DIVISIONS = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")

# The path from a recording up to the nodes whose names the pages print.
_PART = "part"
_UNIT = "part__unit"
_BOOK = "part__unit__book"
_GROUP = "part__unit__book__group"
_CORPUS = "part__unit__book__group__corpus"

_RELATED = (
    "teacher",
    "series",
    "series__sponsor",
    _PART,
    f"{_PART}__sponsor",
    _UNIT,
    f"{_UNIT}__sponsor",
    _BOOK,
    f"{_BOOK}__sponsor",
    _GROUP,
    f"{_GROUP}__sponsor",
    _CORPUS,
    f"{_CORPUS}__sponsor",
)

# gatsby-node.js sorted everything by the first four of these, after the API's
# own ordering (series_sequence, ..., -date) broke ties. Rows that still tie
# (e.g. two parts with the same part sequence and date) are left in the
# order they were created in, as the API left them in the database's.
RECORD_ORDERING = (
    f"{_CORPUS}__sequence",
    f"{_BOOK}__sequence",
    f"{_UNIT}__sequence",
    f"{_PART}__sequence",
    "series__sequence",
    f"{_GROUP}__sequence",
    "-date",
    "id",
)

# The order the old API listed every class in (/all, the feeds): the old model's
# own default ordering.
LISTING_ORDERING = (
    "series__sequence",
    f"{_CORPUS}__sequence",
    f"{_GROUP}__sequence",
    f"{_BOOK}__sequence",
    f"{_UNIT}__sequence",
    f"{_PART}__sequence",
    "series__sequence",
    "-date",
    "id",
)

TALMUD = "talmud"


def with_nodes(queryset: QuerySet[Recording]) -> QuerySet[Recording]:
    """Fetch what a page prints about a recording in the same query."""
    return queryset.select_related(*_RELATED)


def recordings() -> QuerySet[Recording]:
    """Recordings of everything but the Talmud, in the order the Gatsby site saw
    them, without test classes."""
    return (
        with_nodes(Recording.objects.all())
        .exclude(**{f"{_CORPUS}__key": TALMUD})
        .exclude(teacher__lname="Testing")
        .order_by(*RECORD_ORDERING)
    )


def without_placeholders(queryset: QuerySet[Recording]) -> QuerySet[Recording]:
    """Leave out the empty placeholder rows: a "Test Testing" teacher and no
    audio, no audio address and no video (the library audit found 2,302, all in
    the Mishna). The pages already skip every test class (`recordings()`); the
    listings that do not (`/all`, the all-classes feed) use this."""
    nothing = (
        (Q(audio__isnull=True) | Q(audio=""))
        & (Q(audio_url__isnull=True) | Q(audio_url=""))
        & (Q(video_url__isnull=True) | Q(video_url=""))
    )
    return queryset.exclude(Q(teacher__lname="Testing") & nothing)


def where(
    queryset: QuerySet[Recording],
    *,
    division: str | None = None,
    divisions: Sequence[str] | None = None,
    segment: str | None = None,
    section: str | None = None,
    unit: str | None = None,
) -> QuerySet[Recording]:
    """Narrow recordings by the slugs of the nodes above them."""
    if division is not None:
        queryset = queryset.filter(**{f"{_CORPUS}__key": division})
    if divisions is not None:
        queryset = queryset.filter(**{f"{_CORPUS}__key__in": divisions})
    if segment is not None:
        queryset = queryset.filter(**{f"{_GROUP}__slug": segment})
    if section is not None:
        queryset = queryset.filter(**{f"{_BOOK}__slug": section})
    if unit is not None:
        queryset = queryset.filter(**{f"{_UNIT}__slug": unit})
    return queryset


def slugs(queryset: QuerySet[Recording], level: str) -> list[str]:
    """The slugs of one level (`section`, `unit`...) of each recording, in order."""
    path = {"section": _BOOK, "unit": _UNIT}[level]
    return list(queryset.values_list(f"{path}__slug", flat=True))


def lessons(queryset: QuerySet[Recording], teamim: bool = False) -> list[Lesson]:
    """The recordings as the pages read them (with their teamim readings if asked)."""
    if teamim:
        queryset = queryset.prefetch_related(
            Prefetch(
                "teamim_readings",
                queryset=TeamimReading.objects.select_related("reader").order_by("id"),
            )
        )
    return [lesson_of(recording, teamim) for recording in queryset]


# Recordings imported from a teacher's own archive or feed: on the pages, never
# in the site's own Talmud feeds (they have no file on the CDN)
IMPORTED_TALMUD_SERIES = ("salem-archive", "soffer")


def talmud_recordings(
    include_tests: bool = False, include_imported: bool = False
) -> QuerySet[Recording]:
    """Recordings of the Talmud in the order they were made (the pages leave out
    test classes; the feeds never did)."""
    queryset = with_nodes(Recording.objects.all()).filter(**{f"{_CORPUS}__key": TALMUD})
    if not include_tests:
        queryset = queryset.exclude(teacher__lname="Testing")
    if not include_imported:
        queryset = queryset.exclude(series__slug__in=IMPORTED_TALMUD_SERIES)
    return queryset.order_by("id")


def talmud_lessons(queryset: QuerySet[Recording]) -> list[TalmudLesson]:
    return [talmud_lesson_of(recording) for recording in queryset]


def _schedule_recordings() -> QuerySet[Recording]:
    """Every recording a schedule walks through, in order."""
    return (
        with_nodes(Recording.objects.all())
        # show perakim starting with neviim rishonim (sequence 2)...
        .filter(**{f"{_CORPUS}__sequence__gte": 2})
        # ...through ketuvim (sequence 5), inclusive
        .filter(**{f"{_CORPUS}__sequence__lte": 5})
        # TODO(joey): only show one class if the perek has multiple parts
        # introductions should be counted on the same day as chapter 1
        .exclude(**{f"{_UNIT}__slug": "0"})
        .order_by(*LISTING_ORDERING)
    )


def schedule_lessons(limit: int) -> list[Lesson]:
    """The first `limit` classes a schedule walks through."""
    return lessons(_schedule_recordings()[:limit])


def schedule_lesson_count() -> int:
    """How many classes a schedule walks through in all."""
    return _schedule_recordings().count()


@dataclass(frozen=True)
class TrackUnit:
    """One step of a learner's track: a perek, and the recordings to play for
    it (every part of its first series, in order)."""

    unit_id: int
    recording_ids: tuple[int, ...]


# Tanach order: the corpus, the group (e.g. Tere Asar), the sefer, the perek
_TRACK_ORDERING = (
    f"{_CORPUS}__sequence",
    f"{_GROUP}__sequence",
    f"{_BOOK}__sequence",
    f"{_UNIT}__sequence",
    "series__sequence",
    f"{_PART}__sequence",
    "date",
    "id",
)


def track_units(
    divisions: Sequence[str], book: str | None = None, group: str | None = None
) -> list[TrackUnit]:
    """The perakim of these corpora (or one sefer of them) in order, one step
    each, for a learner's personal schedule.

    Unlike `schedule_lessons` (which walks every recording, so a perek with two
    parts or a second series takes two days), each perek is one step: the parts
    of its first series. Introductions (unit "0") and test classes are left out;
    a perek with no recording has no step.
    """
    queryset = Recording.objects.filter(**{f"{_CORPUS}__key__in": divisions})
    if book is not None:
        queryset = queryset.filter(**{f"{_BOOK}__slug": book})
    if group is not None:
        queryset = queryset.filter(**{f"{_GROUP}__slug": group})
    rows = (
        queryset.exclude(**{f"{_UNIT}__slug": "0"})
        .exclude(teacher__lname="Testing")
        .order_by(*_TRACK_ORDERING)
        .values_list("id", _UNIT, "series", _PART)
    )
    steps: dict[int, tuple[int | None, list[int], set[int]]] = {}
    for recording_id, unit_id, series_id, part_id in rows:
        step = steps.setdefault(unit_id, (series_id, [], set()))
        primary_series, recording_ids, parts = step
        # the first series only, and one recording per part
        if series_id == primary_series and part_id not in parts:
            recording_ids.append(recording_id)
            parts.add(part_id)
    return [
        TrackUnit(unit_id=unit_id, recording_ids=tuple(ids))
        for unit_id, (_series, ids, _parts) in steps.items()
    ]


@dataclass(frozen=True)
class SeferUnits:
    """A sefer of Nach and its perakim that have classes (for a progress map)."""

    slug: str
    title: str
    units: tuple[tuple[int, str], ...]  # (unit id, perek slug), in order


def nach_units_by_sefer() -> list[SeferUnits]:
    """Every sefer of Nach with its perakim that have classes, in Tanach order
    (introductions and test classes left out)."""
    rows = (
        where(Recording.objects.all(), divisions=NACH_DIVISIONS)
        .exclude(**{f"{_UNIT}__slug": "0"})
        .exclude(teacher__lname="Testing")
        .order_by(*_TRACK_ORDERING)
        .values_list(f"{_BOOK}__slug", f"{_BOOK}__title", _UNIT, f"{_UNIT}__slug")
    )
    books: dict[str, tuple[str, dict[int, str]]] = {}
    for slug, title, unit_id, unit_slug in rows:
        book = books.setdefault(slug, (title or slug, {}))
        book[1].setdefault(unit_id, unit_slug)
    return [
        SeferUnits(slug=slug, title=title, units=tuple(units.items()))
        for slug, (title, units) in books.items()
    ]


def lessons_by_id(recording_ids: Iterable[int]) -> dict[int, Lesson]:
    """The lessons for these recordings, by recording id."""
    queryset = with_nodes(Recording.objects.filter(pk__in=list(recording_ids)))
    return {lesson.id: lesson for lesson in lessons(queryset)}


_INTEGER_KEY = re.compile(r"0|[1-9][0-9]{0,8}")


def js_key_order(keys: Iterable[str]) -> list[str]:
    """Order keys the way JavaScript lists an object's keys.

    Gatsby grouped records into objects, and iterating one lists integer-like
    keys first in ascending numeric order, then the others in insertion order.
    """
    keys = list(dict.fromkeys(keys))
    numeric = [k for k in keys if _INTEGER_KEY.fullmatch(k)]
    other = [k for k in keys if not _INTEGER_KEY.fullmatch(k)]
    return sorted(numeric, key=int) + other


def neighbors[T](keys: Sequence[T], key: T) -> tuple[T | None, T | None]:
    """The keys before and after key in keys (None at either end)."""
    i = keys.index(key)
    previous = keys[i - 1] if i > 0 else None
    following = keys[i + 1] if i < len(keys) - 1 else None
    return previous, following


def teachers_of(records: Iterable[Lesson | TalmudLesson]) -> list[dict[str, str]]:
    """The distinct teachers of some records, in order of first appearance."""
    seen: set[tuple[str, str, str | None, str]] = set()
    teachers: list[dict[str, str]] = []
    for record in records:
        teacher = record.teacher
        if teacher is None:
            continue
        key = (teacher.title, teacher.fname, teacher.mname, teacher.lname)
        if key in seen:
            continue
        seen.add(key)
        teachers.append(
            {
                "name": display_name(*key),
                "title": teacher.title,
                "lname": teacher.lname,
                "text": teacher.long_bio or teacher.short_bio,
                "url": f"/teachers/{teacher_slug(*key)}/",
            }
        )
    return teachers


def sefer_path(sefer: str) -> str:
    return f"/tanach-study/sefarim/{sefer}/"


def nach_sefer_titles() -> list[tuple[str, str | None]]:
    """(slug, title) of every sefer of Nach with a class, in Tanach order."""
    rows = (
        where(Recording.objects.all(), divisions=NACH_DIVISIONS)
        .exclude(teacher__lname="Testing")
        .order_by(f"{_CORPUS}__sequence", f"{_GROUP}__sequence", f"{_BOOK}__sequence")
        .values_list(f"{_BOOK}__slug", f"{_BOOK}__title")
    )
    return list(dict.fromkeys(rows))


def group_titles(division: str) -> list[tuple[str, str]]:
    """(slug, title) of every group of a corpus with a class (the Parasha Plus
    tracks: Rashi, Ramban...), in order."""
    rows = (
        where(Recording.objects.all(), division=division)
        .exclude(teacher__lname="Testing")
        .exclude(**{f"{_GROUP}__slug": ""})
        .order_by(f"{_GROUP}__sequence", f"{_GROUP}__slug")
        .values_list(f"{_GROUP}__slug", f"{_GROUP}__title")
    )
    return [
        (slug, title or slug.replace("_", " ").title())
        for slug, title in dict.fromkeys(rows)
    ]


def sefer_title(sefer: str) -> str | None:
    """The title of a sefer of Nach (also when one of its perakim has no class)."""
    return (
        Book.objects.filter(slug=sefer, group__corpus__key__in=NACH_DIVISIONS)
        .exclude(title=None)
        .values_list("title", flat=True)
        .first()
    )


def nach_sefer_order() -> list[str]:
    """The sefarim of Neviim and Ketuvim, in the order of the site's navigation."""
    sections = slugs(where(recordings(), divisions=NACH_DIVISIONS), "section")
    return list(dict.fromkeys(sections))


def nach_sefer_records(sefer: str) -> list[Lesson]:
    return lessons(where(recordings(), divisions=NACH_DIVISIONS, section=sefer))


def nach_perek_records(sefer: str, perek: str) -> list[Lesson]:
    """The classes of a perek: Sephardic teachers first, then the rest, each in
    the catalog's order (a stable sort, so nothing moves until a tradition is set)."""
    found = lessons(
        where(recordings(), divisions=NACH_DIVISIONS, section=sefer, unit=perek),
        teamim=True,
    )
    return sorted(found, key=lambda lesson: tradition_rank(lesson.teacher))


def nach_perek_order(sefer: str) -> list[str]:
    units = slugs(where(recordings(), divisions=NACH_DIVISIONS, section=sefer), "unit")
    return js_key_order(units)


def perek_links(sefer: str, perek: str) -> tuple[str | None, str | None]:
    """(previous, next) paths of the perakim around a perek of a sefer."""
    previous, following = neighbors(nach_perek_order(sefer), perek)
    return (
        perek_path(sefer, previous) if previous is not None else None,
        perek_path(sefer, following) if following is not None else None,
    )
