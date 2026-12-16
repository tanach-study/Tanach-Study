"""Daily Tanach: two perakim a day, in order, the same for every learner.

Starting on `start`, each day brings the next two perakim of Neviim and Ketuvim
(one list across the sefarim: a day can end one sefer and begin the next); at the
end it begins again at once. The days with no class follow the Shnayim Layom
Program's annual study calendar: Shabbat, yom tov and Purim are study days, and only
Tisha B'Av is skipped. They are `SkipRules`, the same options a `Schedule` has.
"""

import datetime
from dataclasses import dataclass

from tssite.catalog.api import schedule_perakim
from tssite.schedules.holidays import SkipRules

PER_DAY = 2
# The Israel calendar; Shabbat, yom tov and Purim are study days; Tisha B'Av is not.
DAILY_RULES = SkipRules(
    calendar="israel", shabbat=False, yom_tov=False, purim=False, tisha_bav=True
)


@dataclass(frozen=True)
class DailyPlan:
    day: datetime.date
    # (sefer, perek) slugs of today's perakim; empty on a day off
    perakim: tuple[tuple[str, str], ...]
    # Why there is no class today, or when the first one is; "" otherwise
    note: str = ""


def is_learning_day(day: datetime.date) -> bool:
    return not DAILY_RULES.skips(day)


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
