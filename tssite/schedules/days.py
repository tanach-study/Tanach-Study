"""What a calendar-driven schedule has on one day (the daily parasha).

A schedule that is a function of the date alone: it needs no start date, pace or
pauses, so it is computed, never stored. It follows the model in
docs/design/schedule-model.md: it returns *units* (which part of which parasha),
never recordings; the page picks the recording.
"""

import datetime
from dataclasses import dataclass
from enum import StrEnum

SHABBAT = 5  # Monday = 0; Sunday = 6


class DayKind(StrEnum):
    LEARN = "learn"  # parts to learn
    REST = "rest"  # a holiday (or a week with no parasha)
    REVIEW = "review"  # Shabbat: the week's parts again
    FINISHED = "finished"  # beyond the calendar file


@dataclass(frozen=True)
class PartRef:
    """Part `number` (1 to 6) of one parasha: a unit, however many recordings."""

    sefer: str
    parasha: str
    number: int


@dataclass(frozen=True)
class DayPlan:
    day: datetime.date
    kind: DayKind
    parts: tuple[PartRef, ...] = ()
    # Why there is no class (REST) or what the day is (REVIEW): (English, Hebrew)
    reason: tuple[str, str] | None = None
    # The next learning day (REST, REVIEW)
    next_day: datetime.date | None = None
    # A line for the day: "Double parasha: two parts today."
    note: str = ""
