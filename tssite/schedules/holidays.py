"""The days on which a schedule can hold no class, and the rules that choose them.

A day can be Shabbat (the weekday) and can be a holiday from the table
described next (Rosh Hashanah, Yom Kippur, Sukkot, Chol HaMoed Sukkot, Shemini Atzeret,
Simchat Torah, Pesach, Chol HaMoed Pesach, Shavuot, Purim, Tisha B'Av). A schedule has
`SkipRules`: which calendar it keeps (the diaspora's two-day yom tov or Israel's one)
and the set of day types it skips. `YOM_TOV` and `CHOL_HAMOED` name groups of types,
as shortcuts for choosing them together.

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
from pydantic import BaseModel, ConfigDict

SKIP_DAYS_FILE = Path(__file__).resolve().parent / "data" / "skip_days.json"
FIRST_YEAR = 2020  # the first class on the site is from 2020
LAST_YEAR = 2036

Calendar = Literal["diaspora", "israel"]
CALENDARS: tuple[Calendar, ...] = get_args(Calendar)

# The types of day, in the order they come in the year, with how they are named.
DAY_TYPES: tuple[tuple[str, str], ...] = (
    ("shabbat", "Shabbat"),
    ("rosh_hashanah", "Rosh Hashanah"),
    ("yom_kippur", "Yom Kippur"),
    ("sukkot", "Sukkot (yom tov days)"),
    ("chol_hamoed_sukkot", "Chol HaMoed Sukkot"),
    ("shemini_atzeret", "Shemini Atzeret (with Simchat Torah in Israel)"),
    ("simchat_torah", "Simchat Torah (diaspora)"),
    ("purim", "Purim"),
    ("pesach", "Pesach (yom tov days)"),
    ("chol_hamoed_pesach", "Chol HaMoed Pesach"),
    ("shavuot", "Shavuot"),
    ("tisha_bav", "Tisha B'Av"),
)
DAY_TYPE_KEYS = tuple(key for key, _ in DAY_TYPES)
# Groups of types, as shortcuts for choosing them together.
YOM_TOV = (
    "rosh_hashanah",
    "yom_kippur",
    "sukkot",
    "shemini_atzeret",
    "simchat_torah",
    "pesach",
    "shavuot",
)
CHOL_HAMOED = ("chol_hamoed_sukkot", "chol_hamoed_pesach")
GROUPS = {"yom_tov": YOM_TOV, "chol_hamoed": CHOL_HAMOED}
# What every schedule skipped before the types could be chosen: Shabbat, yom tov,
# Purim and Tisha B'Av.
DEFAULT_SKIP: tuple[str, ...] = tuple(
    key for key in DAY_TYPE_KEYS if key in ("shabbat", "purim", "tisha_bav", *YOM_TOV)
)

# The type of a day, by the name `hdate` gives its holiday.
_HOLIDAY_TYPES = {
    "rosh_hashana_i": "rosh_hashanah",
    "rosh_hashana_ii": "rosh_hashanah",
    "yom_kippur": "yom_kippur",
    "sukkot": "sukkot",
    "sukkot_ii": "sukkot",
    "hol_hamoed_sukkot": "chol_hamoed_sukkot",
    "hoshana_raba": "chol_hamoed_sukkot",
    "shmini_atzeret": "shemini_atzeret",
    "simchat_torah": "simchat_torah",
    "purim": "purim",
    "pesach": "pesach",
    "pesach_ii": "pesach",
    "pesach_vii": "pesach",
    "pesach_viii": "pesach",
    "hol_hamoed_pesach": "chol_hamoed_pesach",
    "shavuot": "shavuot",
    "shavuot_ii": "shavuot",
    "tisha_bav": "tisha_bav",
}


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
    # {calendar: {date: type of day}}
    calendars: dict[Calendar, dict[str, str]]


def _day_type(entries: list[Holiday]) -> str | None:
    """The type of a day that has a holiday, else None.

    A day with more than one holiday has none, as `HDate.is_yom_tov` and
    `HDate.holiday_name` treat it.
    """
    if len(entries) != 1:
        return None
    return _HOLIDAY_TYPES.get(entries[0].name)


@cache
def _year_days(
    hebrew_year: int, any_day: datetime.date, calendar: Calendar
) -> dict[datetime.date, str]:
    """{date: type of day} for the holidays of one Hebrew year, straight from `hdate`."""
    by_day: dict[datetime.date, list[Holiday]] = {}
    for holiday, day in HDate(
        any_day, diaspora=calendar == "diaspora"
    ).get_holidays_for_year():
        by_day.setdefault(day.gdate, []).append(holiday)
    days: dict[datetime.date, str] = {}
    for day, entries in by_day.items():
        kind = _day_type(entries)
        if kind:
            days[day] = kind
    return days


def compute_skip_days(
    first_year: int = FIRST_YEAR,
    last_year: int = LAST_YEAR,
    calendar: Calendar = "diaspora",
) -> dict[datetime.date, str]:
    """{date: type of day} for the holidays of the Gregorian years first_year to last_year."""
    start = datetime.date(first_year, 1, 1)
    end = datetime.date(last_year, 12, 31)
    days: dict[datetime.date, str] = {}
    day = start
    while day <= end:
        hebrew_year = HDate(day, diaspora=calendar == "diaspora").hdate.year
        days.update(_year_days(hebrew_year, day, calendar))
        # jump to the next Hebrew year: Rosh Hashana is in September or October
        day += datetime.timedelta(days=200)
    return {d: n for d, n in sorted(days.items()) if start <= d <= end}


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


def holiday_type(day: datetime.date, calendar: Calendar = "diaspora") -> str | None:
    """The type of holiday on a day, or None for a day with none (Shabbat is not one)."""
    first, last, calendars = _table()
    if first <= day <= last:
        return calendars[calendar].get(day)
    hebrew_year = HDate(day, diaspora=calendar == "diaspora").hdate.year
    return _year_days(hebrew_year, day, calendar).get(day)


def is_holiday_skip(day: datetime.date, calendar: Calendar = "diaspora") -> bool:
    """Whether no class is held on this date for yom tov, Purim or Tisha B'Av (what
    every schedule has always skipped besides Shabbat)."""
    kind = holiday_type(day, calendar)
    return kind is not None and kind in DEFAULT_SKIP


SHABBAT = 5  # datetime.date.weekday()


@dataclass(frozen=True)
class SkipRules:
    """Which days a schedule holds no class: a calendar and the types of day skipped.
    The defaults are how schedules have always run: the diaspora's calendar, and
    Shabbat, yom tov, Purim and Tisha B'Av skipped."""

    calendar: Calendar = "diaspora"
    skip: frozenset[str] = frozenset(DEFAULT_SKIP)

    def skips(self, day: datetime.date) -> bool:
        if "shabbat" in self.skip and day.weekday() == SHABBAT:
            return True
        kind = holiday_type(day, self.calendar)
        return kind is not None and kind in self.skip


# A class is released at 05:00 in New York, without daylight saving: a fixed UTC-4
# offset, so 09:00 UTC all year. Before that moment the schedule is still on
# the previous day.
RELEASE_OFFSET = datetime.timedelta(hours=9)


def schedule_today(now: datetime.datetime | None = None) -> datetime.date:
    """The day a schedule is on right now (the day rolls over at the release time)."""
    now = now or datetime.datetime.now(datetime.UTC)
    return (now - RELEASE_OFFSET).date()
