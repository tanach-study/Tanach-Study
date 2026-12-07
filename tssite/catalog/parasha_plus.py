"""Parasha Plus: extra study tracks (Rashi, Ramban, Midrash...) per sefer."""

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


def plus_for_parasha(sefer: str, parasha: str) -> list[Lesson]:
    """Every Parasha Plus class on one parasha (Rashi, Ramban, Midrash...)."""
    return lessons(
        where(recordings(), division=PLUS_DIVISION, section=sefer, unit=parasha)
    )
