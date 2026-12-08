"""The public surface of `tssite.catalog`: what the pages and feeds ask of the catalog.

Other packages import from here and nowhere else in `tssite.catalog`
(import-linter enforces it). The submodules are exposed as namespaces for now;
they return `Lesson` and `TalmudLesson` objects, never ORM rows.
"""

from tssite.catalog import (
    catalog,
    descriptions,
    library,
    mishna,
    parasha_plus,
    podcast_import,
    programs,
    salem,
    search,
    talmud,
    teachers,
    teamim,
    torah,
)
from tssite.catalog.catalog import (
    LISTING_ORDERING,
    SeferUnits,
    TrackUnit,
    lessons,
    lessons_by_id,
    nach_units_by_sefer,
    schedule_lesson_count,
    schedule_lessons,
    talmud_lessons,
    talmud_recordings,
    track_units,
    with_nodes,
    without_placeholders,
)
from tssite.catalog.lessons import Lesson, TalmudLesson, TeamimItem
from tssite.catalog.steps import lesson_label, lesson_path

__all__ = [
    "LISTING_ORDERING",
    "Lesson",
    "SeferUnits",
    "TalmudLesson",
    "TeamimItem",
    "TrackUnit",
    "catalog",
    "descriptions",
    "lesson_label",
    "lesson_path",
    "lessons",
    "lessons_by_id",
    "library",
    "mishna",
    "nach_units_by_sefer",
    "parasha_plus",
    "podcast_import",
    "programs",
    "salem",
    "schedule_lesson_count",
    "schedule_lessons",
    "search",
    "talmud",
    "talmud_lessons",
    "talmud_recordings",
    "teachers",
    "teamim",
    "torah",
    "track_units",
    "with_nodes",
    "without_placeholders",
]
