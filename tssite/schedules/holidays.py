"""The days on which a schedule can hold no class, and the rules that choose them.

A schedule has `SkipRules`: which calendar it keeps (the diaspora's two-day yom tov or
Israel's one) and which kinds of day it skips (Shabbat, yom tov, Purim, Tisha B'Av),
each on its own. The holidays are in the table described next; Shabbat is the weekday.

`hdate` rebuilds a whole year's table of holidays every time it is asked about a
single day, about 10 ms a call, so a schedule that has run for two years took
seconds to work out. The days are kept in `tssite/schedules/data/skip_days.json` instead,
written by `manage.py generate_skip_days`, and read once per process. A date the
file does not cover is worked out with `hdate` a year at a time, so nothing
breaks when the file runs out; the tests fail well before that so it gets
regenerated.
"""

import datetime
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, Protocol, get_args

from hdate import HDate
from hdate.htables import HolidayTypes
from pydantic import BaseModel, ConfigDict

SKIP_DAYS_FILE = Path(__file__).resolve().parent / "data" / "skip_days.json"
FIRST_YEAR = 2020  # the first class on the site is from 2020
LAST_YEAR = 2036

Calendar = Literal["diaspora", "israel"]
CALENDARS: tuple[Calendar, ...] = get_args(Calendar)
Kind = Literal["yom_tov", "purim", "tisha_bav"]


class Holiday(Protocol):
    """The parts of an `hdate` holiday this module reads (hdate ships no types)."""

    @property
    def type(self) -> object: ...

    @property
    def name(self) -> str: ...


class SkipDays(BaseModel):
    """The shape of skip_days.json."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    first: str
    last: str
    # {calendar: {date: holiday name}}
    calendars: dict[Calendar, dict[str, str]]


def _skipped_name(entries: list[Holiday]) -> str | None:
    """The name of the holiday if a class is skipped for it, else None.

    This is `HDate.is_yom_tov` and `HDate.holiday_name`, including their quirk
    that a day with more than one holiday counts as neither.
    """
    if len(entries) != 1:
        return None
    holiday = entries[0]
    if holiday.type == HolidayTypes.YOM_TOV:
        return holiday.name
    if holiday.type != HolidayTypes.NONE and holiday.name in ("purim", "tisha_bav"):
        return holiday.name
    return None


def kind_of(name: str) -> Kind:
    """Which kind of day a holiday name is: Purim, Tisha B'Av, or else a yom tov."""
    if name == "purim":
        return "purim"
    if name == "tisha_bav":
        return "tisha_bav"
    return "yom_tov"


@cache
def _year_skips(
    hebrew_year: int, any_day: datetime.date, calendar: Calendar
) -> dict[datetime.date, str]:
    """{date: holiday name} for one Hebrew year, straight from `hdate`."""
    by_day: dict[datetime.date, list[Holiday]] = {}
    for holiday, day in HDate(
        any_day, diaspora=calendar == "diaspora"
    ).get_holidays_for_year():
        by_day.setdefault(day.gdate, []).append(holiday)
    skips: dict[datetime.date, str] = {}
    for day, entries in by_day.items():
        name = _skipped_name(entries)
        if name:
            skips[day] = name
    return skips


def compute_skip_days(
    first_year: int = FIRST_YEAR,
    last_year: int = LAST_YEAR,
    calendar: Calendar = "diaspora",
) -> dict[datetime.date, str]:
    """{date: holiday name} for the Gregorian years first_year to last_year."""
    start = datetime.date(first_year, 1, 1)
    end = datetime.date(last_year, 12, 31)
    skips: dict[datetime.date, str] = {}
    day = start
    while day <= end:
        hebrew_year = HDate(day, diaspora=calendar == "diaspora").hdate.year
        skips.update(_year_skips(hebrew_year, day, calendar))
        # jump to the next Hebrew year: Rosh Hashana is in September or October
        day += datetime.timedelta(days=200)
    return {d: n for d, n in sorted(skips.items()) if start <= d <= end}


@cache
def _table() -> tuple[
    datetime.date, datetime.date, dict[Calendar, dict[datetime.date, str]]
]:
    data = SkipDays.model_validate_json(SKIP_DAYS_FILE.read_bytes())
    return (
        datetime.date.fromisoformat(data.first),
        datetime.date.fromisoformat(data.last),
        {
            calendar: {datetime.date.fromisoformat(d): name for d, name in days.items()}
            for calendar, days in data.calendars.items()
        },
    )


def skip_table(
    calendar: Calendar = "diaspora",
) -> tuple[datetime.date, datetime.date, frozenset[datetime.date]]:
    first, last, calendars = _table()
    return first, last, frozenset(calendars[calendar])


def holiday_name(day: datetime.date, calendar: Calendar = "diaspora") -> str | None:
    """The name of the holiday on which no class is held on this date, if any."""
    first, last, calendars = _table()
    if first <= day <= last:
        return calendars[calendar].get(day)
    hebrew_year = HDate(day, diaspora=calendar == "diaspora").hdate.year
    return _year_skips(hebrew_year, day, calendar).get(day)


def is_holiday_skip(day: datetime.date, calendar: Calendar = "diaspora") -> bool:
    """Whether no class is held on this date for a holiday."""
    return holiday_name(day, calendar) is not None


SHABBAT = 5  # datetime.date.weekday()


@dataclass(frozen=True)
class SkipRules:
    """Which days a schedule holds no class. The defaults are how schedules have
    always run: the diaspora's calendar, and every kind of day skipped."""

    calendar: Calendar = "diaspora"
    shabbat: bool = True
    yom_tov: bool = True
    purim: bool = True
    tisha_bav: bool = True

    def skips(self, day: datetime.date) -> bool:
        if self.shabbat and day.weekday() == SHABBAT:
            return True
        name = holiday_name(day, self.calendar)
        if name is None:
            return False
        kind = kind_of(name)
        return (
            (kind == "yom_tov" and self.yom_tov)
            or (kind == "purim" and self.purim)
            or (kind == "tisha_bav" and self.tisha_bav)
        )


# A class is released at 05:00 in New York, without daylight saving: a fixed UTC-4
# offset, so 09:00 UTC all year. Before that moment the schedule is still on
# the previous day.
RELEASE_OFFSET = datetime.timedelta(hours=9)


def schedule_today(now: datetime.datetime | None = None) -> datetime.date:
    """The day a schedule is on right now (the day rolls over at the release time)."""
    now = now or datetime.datetime.now(datetime.UTC)
    return (now - RELEASE_OFFSET).date()
