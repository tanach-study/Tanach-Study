"""Daily Tanach: two perakim a day, in order, the same for every learner.

Starting on `start`, each learning day (not Shabbat, yom tov, Purim or Tisha
B'Av) brings the next two perakim of Neviim and Ketuvim; at the end it begins
again. The same days are skipped as in `Schedule.get_classes`.
"""

import datetime
from dataclasses import dataclass

from tssite.catalog.api import schedule_perakim
from tssite.schedules.holidays import is_holiday_skip

PER_DAY = 2
SHABBAT = 5  # datetime.date.weekday()


@dataclass(frozen=True)
class DailyPlan:
    day: datetime.date
    # (sefer, perek) slugs of today's perakim; empty on a day off
    perakim: tuple[tuple[str, str], ...]
    # Why there is no class today, or when the first one is; "" otherwise
    note: str = ""


def is_learning_day(day: datetime.date) -> bool:
    return day.weekday() != SHABBAT and not is_holiday_skip(day)


def learning_days_before(start: datetime.date, day: datetime.date) -> int:
    """How many learning days there were from `start` up to (not including) `day`."""
    count = 0
    current = start
    while current < day:
        if is_learning_day(current):
            count += 1
        current += datetime.timedelta(days=1)
    return count


def plan_for(day: datetime.date, start: datetime.date) -> DailyPlan:
    if day < start:
        return DailyPlan(day, (), f"Starts {start:%B} {start.day}")
    if not is_learning_day(day):
        return DailyPlan(day, (), "No class today")
    perakim = schedule_perakim()
    if not perakim:
        return DailyPlan(day, (), "No class today")
    first = learning_days_before(start, day) * PER_DAY
    return DailyPlan(
        day,
        tuple(perakim[(first + n) % len(perakim)] for n in range(PER_DAY)),
    )
