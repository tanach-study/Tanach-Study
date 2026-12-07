"""Which days a schedule learns on, and what a learner's schedule has for a day.

`learning_dates` is the walk `Schedule.get_classes` has always made (skip a
pause's days when one starts, then Shabbat and the holidays in
`holidays.is_holiday_skip`), pulled out so a learner's personal schedule uses
the very same days. `schedule_day` answers "what is on today" for a personal
schedule: its track's perakim, `per_day` of them on each learning day.
"""

import datetime
import zoneinfo
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from typing import Protocol

from tssite.catalog.api import TrackUnit
from tssite.schedules.holidays import holiday_name, is_holiday_skip
from tssite.schedules.tracks import Track, get_track

SHABBAT = 5  # Monday = 0; Sunday = 6
# A schedule finishing further off than this is not worked out day by day
MAX_DAYS = 365 * 30


class Pause(Protocol):
    @property
    def start_date(self) -> datetime.date: ...

    @property
    def end_date(self) -> datetime.date: ...


def learning_dates(
    start: datetime.date,
    pauses: Iterable[Pause],
    until: datetime.date | None = None,
) -> Iterator[datetime.date]:
    """The days a schedule holds a class, from `start` on (through `until`).

    Exactly the walk `Schedule.get_classes` made, quirks included: a pause skips
    `max(1, (end - start).days)` days from its start date, and a jump past
    `until` still yields the day it lands on.
    """
    pauses = list(pauses)
    offset = 0
    day = start
    while until is None or day <= until:
        for pause in pauses:
            if pause.start_date == day:
                offset += max(1, (pause.end_date - pause.start_date).days)
                day = start + datetime.timedelta(days=offset)
        if day.weekday() == SHABBAT or is_holiday_skip(day):
            offset += 1
            day = start + datetime.timedelta(days=offset)
            continue
        yield day
        offset += 1
        day = start + datetime.timedelta(days=offset)
        if offset > MAX_DAYS:
            return


def paused_days(pauses: Iterable[Pause]) -> set[datetime.date]:
    days: set[datetime.date] = set()
    for pause in pauses:
        length = max(1, (pause.end_date - pause.start_date).days)
        days.update(
            pause.start_date + datetime.timedelta(days=n) for n in range(length)
        )
    return days


class DayKind(StrEnum):
    LEARN = "learn"  # perakim to learn
    REST = "rest"  # Shabbat, a holiday or a pause
    NOT_STARTED = "not_started"
    FINISHED = "finished"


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

    @property
    def percent(self) -> int:
        return min(100, self.done_before * 100 // self.total) if self.total else 0


def rest_reason(day: datetime.date, pauses: Iterable[Pause]) -> tuple[str, str]:
    if day in paused_days(pauses):
        return ("Paused", "הפסקה")
    if day.weekday() == SHABBAT:
        return ("Shabbat", "שבת")
    return holiday_name(day) or ("Yom Tov", "יום טוב")


class PersonalSchedule(Protocol):
    """What `schedule_day` reads of a `Schedule`."""

    @property
    def start_date(self) -> datetime.date: ...

    @property
    def track(self) -> str: ...

    @property
    def per_day(self) -> int: ...


def track_of(key: str) -> Track:
    """The track stored as `key`; an unknown key falls back to all of Nach."""
    return get_track(key) or get_track("nach") or _missing()


def _missing() -> Track:  # pragma: no cover - "nach" is always registered
    raise LookupError("the nach track is missing")


def schedule_day(
    schedule: PersonalSchedule,
    day: datetime.date,
    pauses: Iterable[Pause] = (),
    units: list[TrackUnit] | None = None,
) -> DayPlan:
    """What a personal schedule has on `day`."""
    pauses = list(pauses)
    steps = units if units is not None else track_of(schedule.track).units()
    per_day = max(1, schedule.per_day)
    total = len(steps)
    if day < schedule.start_date:
        first = next(learning_dates(schedule.start_date, pauses), None)
        return DayPlan(
            day,
            DayKind.NOT_STARTED,
            tuple(steps[:per_day]),
            0,
            total,
            next_day=first,
        )
    learned_days = 0
    today_is_learning = False
    for date in learning_dates(schedule.start_date, pauses, until=day):
        if date > day:
            break
        if date == day:
            today_is_learning = True
            break
        learned_days += 1
    done = min(total, learned_days * per_day)
    if done >= total:
        return DayPlan(day, DayKind.FINISHED, (), total, total)
    upcoming = tuple(steps[done : done + per_day])
    if today_is_learning:
        return DayPlan(day, DayKind.LEARN, upcoming, done, total)
    after = learning_dates(day + datetime.timedelta(days=1), pauses)
    return DayPlan(
        day,
        DayKind.REST,
        upcoming,
        done,
        total,
        reason=rest_reason(day, pauses),
        next_day=next(after, None),
    )


def finish_date(
    start: datetime.date, per_day: int, total: int, pauses: Iterable[Pause] = ()
) -> datetime.date | None:
    """The last learning day of a schedule with `total` perakim."""
    days_needed = -(-total // max(1, per_day))
    last = None
    for n, date in enumerate(learning_dates(start, pauses), start=1):
        last = date
        if n >= days_needed:
            return last
    return last


def upcoming_days(
    start: datetime.date,
    per_day: int,
    units: list[TrackUnit],
    count: int,
    pauses: Iterable[Pause] = (),
) -> list[tuple[datetime.date, tuple[TrackUnit, ...]]]:
    """The first `count` learning days and their perakim (for a preview)."""
    per_day = max(1, per_day)
    days: list[tuple[datetime.date, tuple[TrackUnit, ...]]] = []
    for n, date in enumerate(learning_dates(start, pauses)):
        chunk = tuple(units[n * per_day : (n + 1) * per_day])
        if not chunk or len(days) >= count:
            break
        days.append((date, chunk))
    return days


@cache
def _zones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())


def valid_timezone(name: str) -> bool:
    return name == "UTC" or name in _zones()


def local_today(timezone_name: str, now: datetime.datetime) -> datetime.date:
    """Today's date in an IANA time zone (UTC if it is not one)."""
    if not valid_timezone(timezone_name):
        return now.astimezone(datetime.UTC).date()
    return now.astimezone(zoneinfo.ZoneInfo(timezone_name)).date()
