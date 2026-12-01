"""Parasha Study Plus: extra study tracks (Rashi, Ramban, Midrash...) per sefer."""

from tssite.legacy.models import Class

from .catalog import classes, with_teachers

PLUS_DIVISION = "parasha"


def sefer_path(track: str, sefer: str) -> str:
    return f"/parasha-plus-study/sefarim/{track}/{sefer}/"


def plus_records(track: str, sefer: str) -> list[Class]:
    """The recordings of one track for one sefer, in the order of its list."""
    return list(
        with_teachers(
            classes().filter(division=PLUS_DIVISION, segment=track, section=sefer)
        )
    )
