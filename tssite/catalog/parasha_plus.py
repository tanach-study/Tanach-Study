"""Parasha Study Plus: extra study tracks (Rashi, Ramban, Midrash...) per sefer."""

from .catalog import lessons, recordings, where
from .lessons import Lesson
from .torah import torah_classes

PLUS_DIVISION = "parasha"


def sefer_path(track: str, sefer: str) -> str:
    return f"/parasha-plus-study/sefarim/{track}/{sefer}/"


def playable(lesson: Lesson) -> bool:
    """A class with something to play: an audio file or a video.

    Many tracks list classes that were never recorded; the pages leave them out
    rather than show a card that cannot play. The rows stay in the database.
    """
    return bool(lesson.audio) or bool(lesson.video_url)


def plus_records(track: str, sefer: str) -> list[Lesson]:
    """The playable recordings of one track for one sefer, in the order of its list."""
    return [
        lesson
        for lesson in lessons(
            where(recordings(), division=PLUS_DIVISION, segment=track, section=sefer)
        )
        if playable(lesson)
    ]


def week_tracks(sefer: str, parasha: str) -> list[tuple[str, str]]:
    """The tracks with a playable class on this parasha, as (slug, title), in track
    order."""
    seen: dict[str, str] = {}
    for lesson in lessons(
        where(recordings(), division=PLUS_DIVISION, section=sefer, unit=parasha)
    ):
        if lesson.segment and playable(lesson):
            seen.setdefault(lesson.segment, lesson.segment_title or lesson.segment)
    return list(seen.items())


def parasha_names(sefer: str) -> dict[str, str]:
    """Parasha Study's names for the parashot of a sefer, by slug.

    The tracks use the same slugs as Parasha Study, whose names are the reference:
    a track's own unit title can hold a class's topic instead of the parasha's name.
    A track's unit with no Parasha Study namesake (a festival class) is not a
    parasha.
    """
    rows = (
        where(torah_classes(), section=sefer)
        .order_by()
        .values_list("part__unit__slug", "part__unit__title")
        .distinct()
    )
    return {slug: title or slug for slug, title in rows}


def class_name(lesson: Lesson, names: dict[str, str]) -> str:
    """What a track's class is on: "Parashat Vaera", or a festival's own title."""
    if lesson.unit in names:
        return f"Parashat {names[lesson.unit]}"
    return lesson.unit_title or lesson.unit
