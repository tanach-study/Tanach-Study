"""The days on which a schedule holds no class because of a holiday.

Yom tov, Purim and Tisha B'Av, as kept in the diaspora (the default, what every
schedule has always done) or in Israel (one day of yom tov). Shabbat is not here;
the schedules skip it themselves.

`hdate` rebuilds a whole year's table of holidays every time it is asked about a
single day, about 10 ms a call, so a schedule that has run for two years took
seconds to work out. The days are kept in `tssite/schedules/data/skip_days.json` instead,
written by `manage.py generate_skip_days`, and read once per process. A date the
file does not cover is worked out with `hdate` a year at a time, so nothing
breaks when the file runs out; the tests fail well before that so it gets
regenerated.
"""

import datetime
from functools import cache
from pathlib import Path
from typing import Protocol

from hdate import HDate
from hdate.htables import HolidayTypes
from pydantic import BaseModel, ConfigDict

SKIP_DAYS_FILE = Path(__file__).resolve().parent / "data" / "skip_days.json"
FIRST_YEAR = 2020  # the first class on the site is from 2020
LAST_YEAR = 2036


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
    days: dict[str, str]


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


@cache
def _year_skips(
    hebrew_year: int, any_day: datetime.date, diaspora: bool = True
) -> dict[datetime.date, str]:
    """{date: holiday name} for one Hebrew year, straight from `hdate`."""
    by_day: dict[datetime.date, list[Holiday]] = {}
    for holiday, day in HDate(any_day, diaspora=diaspora).get_holidays_for_year():
        by_day.setdefault(day.gdate, []).append(holiday)
    skips: dict[datetime.date, str] = {}
    for day, entries in by_day.items():
        name = _skipped_name(entries)
        if name:
            skips[day] = name
    return skips


def compute_skip_days(
    first_year: int = FIRST_YEAR, last_year: int = LAST_YEAR
) -> dict[datetime.date, str]:
    """{date: holiday name} for the Gregorian years first_year to last_year."""
    start = datetime.date(first_year, 1, 1)
    end = datetime.date(last_year, 12, 31)
    skips: dict[datetime.date, str] = {}
    day = start
    while day <= end:
        hebrew_year = HDate(day, diaspora=True).hdate.year
        skips.update(_year_skips(hebrew_year, day))
        # jump to the next Hebrew year: Rosh Hashana is in September or October
        day += datetime.timedelta(days=200)
    return {d: n for d, n in sorted(skips.items()) if start <= d <= end}


@cache
def skip_table() -> tuple[datetime.date, datetime.date, frozenset[datetime.date]]:
    data = SkipDays.model_validate_json(SKIP_DAYS_FILE.read_bytes())
    return (
        datetime.date.fromisoformat(data.first),
        datetime.date.fromisoformat(data.last),
        frozenset(datetime.date.fromisoformat(d) for d in data.days),
    )


@cache
def _named_table() -> dict[datetime.date, str]:
    data = SkipDays.model_validate_json(SKIP_DAYS_FILE.read_bytes())
    return {datetime.date.fromisoformat(d): n for d, n in data.days.items()}


# How the learner's pages name a day off (English, Hebrew)
HOLIDAY_NAMES: dict[str, tuple[str, str]] = {
    "rosh_hashana": ("Rosh Hashana", "ראש השנה"),
    "yom_kippur": ("Yom Kippur", "יום כיפור"),
    "sukkot": ("Sukkot", "סוכות"),
    "shmini_atzeret": ("Shemini Atzeret", "שמיני עצרת"),
    "simchat_torah": ("Simchat Torah", "שמחת תורה"),
    "pesach": ("Pesach", "פסח"),
    "shavuot": ("Shavuot", "שבועות"),
    "purim": ("Purim", "פורים"),
    "tisha_bav": ("Tisha B'Av", "תשעה באב"),
}


def holiday_name(
    day: datetime.date, calendar: str = "diaspora"
) -> tuple[str, str] | None:
    """(English, Hebrew) name of the holiday no class is held for on this date."""
    first, last, _days = skip_table()
    if calendar == "israel":
        key = _israel_skips(day.year).get(day)
    elif first <= day <= last:
        key = _named_table().get(day)
    else:
        key = _year_skips(HDate(day, diaspora=True).hdate.year, day).get(day)
    if key is None:
        return None
    # "pesach_vii" and "rosh_hashana_ii" are named for their holiday
    for prefix, names in HOLIDAY_NAMES.items():
        if key == prefix or key.startswith(prefix + "_"):
            return names
    return (key.replace("_", " ").title(), "")


@cache
def _israel_skips(gregorian_year: int) -> dict[datetime.date, str]:
    """The skip days of a Gregorian year as kept in Israel (one day of yom tov).

    Israel keeps a subset of the diaspora's days, so this is worked out with
    `hdate` (a year at a time, cached) rather than stored in a second file.
    """
    days: dict[datetime.date, str] = {}
    for probe in (
        datetime.date(gregorian_year, 1, 1),
        datetime.date(gregorian_year, 10, 15),
    ):
        hebrew_year = HDate(probe, diaspora=False).hdate.year
        days.update(_year_skips(hebrew_year, probe, False))
        days.update(
            _year_skips(hebrew_year - 1, probe - datetime.timedelta(days=380), False)
        )
    return {d: name for d, name in days.items() if d.year == gregorian_year}


def is_holiday_skip(day: datetime.date, calendar: str = "diaspora") -> bool:
    """Whether no class is held on this date for a holiday, outside Israel (the
    default, what every schedule has always done) or in Israel."""
    if calendar == "israel":
        return day in _israel_skips(day.year)
    first, last, days = skip_table()
    if first <= day <= last:
        return day in days
    return day in _year_skips(HDate(day, diaspora=True).hdate.year, day)


# A class is released at 05:00 in New York, without daylight saving: a fixed UTC-4
# offset, so 09:00 UTC all year. Before that moment the schedule is still on
# the previous day.
RELEASE_OFFSET = datetime.timedelta(hours=9)


def schedule_today(now: datetime.datetime | None = None) -> datetime.date:
    """The day a schedule is on right now (the day rolls over at the release time)."""
    now = now or datetime.datetime.now(datetime.UTC)
    return (now - RELEASE_OFFSET).date()
