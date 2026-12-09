"""Queries behind the public pages.

These reproduce how gatsby-node.js grouped and ordered the data from /all, but
only fetch the rows a page needs.
"""

import re
from collections.abc import Iterable, Sequence

from django.db.models import Prefetch, QuerySet

from tssite.catalog.lessons import (
    Lesson,
    TalmudLesson,
    lesson_of,
    talmud_lesson_of,
)
from tssite.core.paths import perek_path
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


def talmud_recordings(include_tests: bool = False) -> QuerySet[Recording]:
    """Recordings of the Talmud in the order they were made (the pages leave out
    test classes; the feeds never did)."""
    queryset = with_nodes(Recording.objects.all()).filter(**{f"{_CORPUS}__key": TALMUD})
    if not include_tests:
        queryset = queryset.exclude(teacher__lname="Testing")
    return queryset.order_by("id")


def talmud_lessons(queryset: QuerySet[Recording]) -> list[TalmudLesson]:
    return [talmud_lesson_of(recording) for recording in queryset]


def _schedule_recordings() -> QuerySet[Recording]:
    """Every recording a schedule walks through, a perek's recordings together
    and in the perek's place, so the walk follows the order of the Tanach."""
    return (
        with_nodes(Recording.objects.all())
        # show perakim starting with neviim rishonim (sequence 2)...
        .filter(**{f"{_CORPUS}__sequence__gte": 2})
        # ...through ketuvim (sequence 5), inclusive
        .filter(**{f"{_CORPUS}__sequence__lte": 5})
        # TODO(joey): introductions should be counted on the same day as chapter 1
        .exclude(**{f"{_UNIT}__slug": "0"})
        .order_by(
            f"{_CORPUS}__sequence",
            f"{_GROUP}__sequence",
            f"{_BOOK}__sequence",
            f"{_UNIT}__sequence",
            "series__sequence",
            f"{_PART}__sequence",
            "-date",
            "id",
        )
    )


def _schedule_perek_ids() -> list[int]:
    """One recording id for each perek a schedule walks through, in order: the
    first listed (the first series, the first part). A perek with several parts
    or teachers is still one perek."""
    first: dict[int, int] = {}
    for unit_id, recording_id in _schedule_recordings().values_list(
        f"{_UNIT}_id", "id"
    ):
        first.setdefault(unit_id, recording_id)
    return list(first.values())


def schedule_lessons(limit: int) -> list[Lesson]:
    """The first `limit` perakim a schedule walks through, each as its first
    recording."""
    ids = _schedule_perek_ids()[:limit]
    by_id = {
        record.id: record
        for record in lessons(_schedule_recordings().filter(id__in=ids))
    }
    return [by_id[i] for i in ids]


def schedule_lesson_count() -> int:
    """How many perakim a schedule walks through in all."""
    return len(_schedule_perek_ids())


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


def nach_sefer_order() -> list[str]:
    """The sefarim of Neviim and Ketuvim, in the order of the site's navigation."""
    sections = slugs(where(recordings(), divisions=NACH_DIVISIONS), "section")
    return list(dict.fromkeys(sections))


def nach_sefer_records(sefer: str) -> list[Lesson]:
    return lessons(where(recordings(), divisions=NACH_DIVISIONS, section=sefer))


def nach_perek_records(sefer: str, perek: str) -> list[Lesson]:
    return lessons(
        where(recordings(), divisions=NACH_DIVISIONS, section=sefer, unit=perek),
        teamim=True,
    )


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


def schedule_perakim() -> list[tuple[str, str]]:
    """The (sefer, perek) slugs a schedule walks through, in order, once each
    (a perek with several recordings counts once)."""
    rows = _schedule_recordings().values_list(f"{_BOOK}__slug", f"{_UNIT}__slug")
    return list(dict.fromkeys(rows))
