"""How a step of any track is named and linked: a perek of Nach, a part of a
parasha, a perek or mishna of the Mishna, a daf of the Talmud."""

from tssite.core.paths import perek_path

from .lessons import Lesson
from .mishna import perek_path as mishna_perek_path
from .parasha_plus import sefer_path as plus_sefer_path
from .talmud import daf_path
from .torah import parasha_path


def _title(value: str) -> str:
    return value.replace("_", " ").replace("-", " ").title()


def lesson_path(lesson: Lesson) -> str:
    """The page of the lesson's unit."""
    segment = lesson.segment or ""
    if lesson.division == "torah":
        return parasha_path(lesson.section, lesson.unit)
    if lesson.division == "parasha":
        return plus_sefer_path(segment, lesson.section)
    if lesson.division == "mishna":
        return mishna_perek_path(segment, lesson.section, lesson.unit)
    if lesson.division == "talmud":
        return daf_path(segment, lesson.section, lesson.unit)
    return perek_path(lesson.section, lesson.unit)


def lesson_label(lesson: Lesson) -> str:
    """ "Yehoshua 1", "Vayeshev, part 3", "Berakhot 1:2", "Arachin 2"."""
    book = lesson.section_title or _title(lesson.section)
    if lesson.division == "torah":
        name = lesson.unit_title or _title(lesson.unit)
        return f"{name}, part {lesson.part}" if lesson.part else name
    if lesson.division == "parasha":
        name = lesson.unit_title or _title(lesson.unit)
        return f"{book}: {name}"
    if lesson.division == "mishna" and lesson.part and lesson.part.isdigit():
        return f"{book} {lesson.unit}:{lesson.part}"
    if lesson.division == "talmud":
        return f"{book} {lesson.unit}"
    return f"{book} {lesson.unit}"
