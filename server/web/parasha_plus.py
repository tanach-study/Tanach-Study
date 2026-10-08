"""Parasha Study Plus: extra study tracks (Rashi, Ramban, Midrash...) per sefer."""

from .catalog import classes, with_teachers

PLUS_DIVISION = "parasha"


def sefer_path(track, sefer):
    return f"/parasha-plus-study/sefarim/{track}/{sefer}/"


def plus_records(track, sefer):
    """The recordings of one track for one sefer, in the order of its list."""
    return list(
        with_teachers(
            classes().filter(division=PLUS_DIVISION, segment=track, section=sefer)
        )
    )
