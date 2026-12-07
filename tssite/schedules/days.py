"""What a schedule has on a day (shared by `plan` and the calendar-driven
tracks, which `tracks` registers)."""

import datetime
from dataclasses import dataclass
from enum import StrEnum

from tssite.catalog.api import TrackUnit

SHABBAT = 5  # Monday = 0; Sunday = 6


class DayKind(StrEnum):
    LEARN = "learn"  # perakim to learn
    REST = "rest"  # Shabbat, a holiday or a pause
    NOT_STARTED = "not_started"
    FINISHED = "finished"
    REVIEW = "review"  # Shabbat of the daily parasha: the week's parts again


@dataclass(frozen=True)
class DayPlan:
    day: datetime.date
    kind: DayKind
    # The perakim for the day (LEARN), or the next ones (REST, NOT_STARTED)
    steps: tuple[TrackUnit, ...]
    # How many perakim the schedule had before this day, and in all
    done_before: int
    total: int
    # Why there is no class (REST): ("Shabbat", "שבת"), a holiday or a pause
    reason: tuple[str, str] | None = None
    # The next learning day (REST, NOT_STARTED)
    next_day: datetime.date | None = None
    # A line for the day: "Double parasha: two parts today"
    note: str = ""

    @property
    def percent(self) -> int:
        return min(100, self.done_before * 100 // self.total) if self.total else 0
