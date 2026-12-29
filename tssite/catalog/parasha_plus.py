"""Parasha Study Plus: extra study tracks (Rashi, Ramban, Midrash...) per sefer."""

from .catalog import lessons, recordings, where
from .lessons import Lesson

PLUS_DIVISION = "parasha"


def sefer_path(track: str, sefer: str) -> str:
    return f"/parasha-plus-study/sefarim/{track}/{sefer}/"


def plus_records(track: str, sefer: str) -> list[Lesson]:
    """The recordings of one track for one sefer, in the order of its list."""
    return lessons(
        where(recordings(), division=PLUS_DIVISION, segment=track, section=sefer)
    )


def week_tracks(sefer: str, parasha: str) -> list[tuple[str, str]]:
    """The tracks with a class on this parasha, as (slug, title), in track order."""
    seen: dict[str, str] = {}
    for lesson in lessons(
        where(recordings(), division=PLUS_DIVISION, section=sefer, unit=parasha)
    ):
        if lesson.segment:
            seen.setdefault(lesson.segment, lesson.segment_title or lesson.segment)
    return list(seen.items())
