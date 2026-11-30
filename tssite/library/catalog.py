"""Queries behind the public pages.

These reproduce how gatsby-node.js grouped and ordered the data from /all, but
only fetch the rows a page needs.
"""

import re
from collections.abc import Iterable, Sequence

from django.db.models import Prefetch, QuerySet

from tssite.core.paths import perek_path
from tssite.legacy.models import Class, TalmudStudy, Teamim
from tssite.people.api import display_name, teacher_slug

NACH_DIVISIONS = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")

# gatsby-node.js sorted everything by the first four of these, after the API's
# own ordering (series_sequence, ..., -date) broke ties. Rows that still tie
# (e.g. two parts with the same part_sequence and date) are left in the
# database's order, as the API left them.
RECORD_ORDERING = (
    "division_sequence",
    "section_sequence",
    "unit_sequence",
    "part_sequence",
    "series_sequence",
    "segment_sequence",
    "-date",
)


def classes() -> QuerySet[Class]:
    """Classes in the order the Gatsby site saw them, without test classes."""
    return Class.objects.exclude(teacher__lname="Testing").order_by(*RECORD_ORDERING)


def schedule_classes() -> QuerySet[Class]:
    """Every class a schedule walks through, in order."""
    # show perakim starting with neviim rishonim (division=2)...
    records = Class.objects.filter(division_sequence__gte=2)
    # ...through ketuvim (division=5), inclusive
    records = records.filter(division_sequence__lte=5)
    # TODO(joey): only show one class if the perek has multiple parts
    # records = records.filter(part='')
    # introductions should be counted on the same day as chapter 1
    return records.exclude(unit="0")


def with_teachers(queryset: QuerySet[Class]) -> QuerySet[Class]:
    return queryset.select_related("teacher")


def teamim_rank() -> dict[int, int]:
    """Each teamim id's position in an unfiltered query, which is the order the
    old /all API listed readers in. A filtered query can come back in another
    order (e.g. through an index), so the readers on a page are sorted by this."""
    return {pk: i for i, pk in enumerate(Teamim.objects.values_list("id", flat=True))}


def with_teachers_and_teamim(queryset: QuerySet[Class]) -> QuerySet[Class]:
    return with_teachers(queryset).prefetch_related(
        Prefetch("teamim_set", queryset=Teamim.objects.select_related("reader"))
    )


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


def teachers_of(records: Iterable[Class | TalmudStudy]) -> list[dict[str, str]]:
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
    sections = (
        classes().filter(division__in=NACH_DIVISIONS).values_list("section", flat=True)
    )
    return list(dict.fromkeys(sections))


def nach_sefer_records(sefer: str) -> list[Class]:
    return list(
        with_teachers(classes().filter(division__in=NACH_DIVISIONS, section=sefer))
    )


def nach_perek_records(sefer: str, perek: str) -> list[Class]:
    return list(
        with_teachers_and_teamim(
            classes().filter(division__in=NACH_DIVISIONS, section=sefer, unit=perek)
        )
    )


def nach_perek_order(sefer: str) -> list[str]:
    units = (
        classes()
        .filter(division__in=NACH_DIVISIONS, section=sefer)
        .values_list("unit", flat=True)
    )
    return js_key_order(units)


def perek_links(sefer: str, perek: str) -> tuple[str | None, str | None]:
    """(previous, next) paths of the perakim around a perek of a sefer."""
    previous, following = neighbors(nach_perek_order(sefer), perek)
    return (
        perek_path(sefer, previous) if previous is not None else None,
        perek_path(sefer, following) if following is not None else None,
    )
