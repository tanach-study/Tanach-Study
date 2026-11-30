"""Teachers: the list of everyone who has taught, and their pages.

Reproduces how gatsby-node.js built the list from the recordings.
"""

from functools import cmp_to_key

from tssite.people.api import Teacher, display_name, teacher_slug

from . import talmud
from .catalog import recordings


def _js_compare(a: str | None, b: str | None) -> int:
    """Compare two values the way JavaScript's > and < operators do.

    A missing value (None) is neither greater nor less than anything.
    """
    if a is None or b is None:
        return 0
    return (a > b) - (a < b)


def _order(a: Teacher, b: Teacher) -> int:
    """The Gatsby site's sort: last name, then first name, then middle name."""
    for field in ("lname", "fname", "mname"):
        result = _js_compare(getattr(a, field), getattr(b, field))
        if result:
            return result
    return 0


def all_teachers() -> list[Teacher]:
    """Teachers with a recording, sorted as on the Teachers page.

    Matches the Gatsby site: test classes are skipped, a teacher is counted once
    (by name), and someone without a title, first name and last name is left out.
    """
    teacher_ids: list[int | None] = list(
        recordings().values_list("teacher_id", flat=True)
    )
    teacher_ids += talmud.talmud_studies().values_list("teacher_id", flat=True)
    teachers_by_id = Teacher.objects.in_bulk(
        [teacher_id for teacher_id in teacher_ids if teacher_id is not None]
    )

    seen = set()
    teachers = []
    for teacher_id in dict.fromkeys(teacher_ids):
        teacher = teachers_by_id.get(teacher_id)
        if teacher is None:
            continue
        key = (teacher.title, teacher.fname, teacher.mname, teacher.lname)
        # ("a b c d" is a placeholder person in the data)
        if key in seen or key == ("a", "b", "c", "d"):
            continue
        seen.add(key)
        if teacher.title and teacher.fname and teacher.lname:
            teachers.append(teacher)
    return sorted(teachers, key=cmp_to_key(_order))


def slug_of(teacher: Teacher) -> str:
    return teacher_slug(teacher.title, teacher.fname, teacher.mname, teacher.lname)


def list_name(teacher: Teacher) -> str:
    """The name on the Teachers page's cards (a plain join, unlike the others)."""
    parts = [teacher.title, teacher.fname]
    if teacher.mname:
        parts.append(teacher.mname)
    parts.append(teacher.lname)
    return " ".join(parts)


def full_name(teacher: Teacher) -> str:
    return display_name(teacher.title, teacher.fname, teacher.mname, teacher.lname)
