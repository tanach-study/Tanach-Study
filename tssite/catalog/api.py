"""The public surface of `tssite.catalog`: what the pages and feeds ask of the catalog.

Other packages import from here and nowhere else in `tssite.catalog`
(import-linter enforces it). The submodules are exposed as namespaces for now;
they return `Lesson` and `TalmudLesson` objects, never ORM rows.
"""

from tssite.catalog import (
    catalog,
    library,
    mishna,
    parasha_plus,
    talmud,
    teachers,
    torah,
)
from tssite.catalog.catalog import (
    LISTING_ORDERING,
    lessons,
    schedule_lesson_count,
    schedule_lessons,
    schedule_perakim,
    talmud_lessons,
    talmud_recordings,
    with_nodes,
)
from tssite.catalog.lessons import Lesson, TalmudLesson, TeamimItem

__all__ = [
    "LISTING_ORDERING",
    "Lesson",
    "TalmudLesson",
    "TeamimItem",
    "catalog",
    "lessons",
    "library",
    "mishna",
    "parasha_plus",
    "schedule_lesson_count",
    "schedule_lessons",
    "schedule_perakim",
    "talmud",
    "talmud_lessons",
    "talmud_recordings",
    "teachers",
    "torah",
    "with_nodes",
]
