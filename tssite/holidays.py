"""The days on which a schedule holds no class because of a holiday.

Yom tov, Purim and Tisha B'Av, as kept in the diaspora. (Shabbat is not here;
Schedule.get_classes skips it itself.)

`hdate` rebuilds a whole year's table of holidays every time it is asked about a
single day, about 10 ms a call, so a schedule that has run for two years took
seconds to work out. The days are kept in `tssite/data/skip_days.json` instead,
written by `manage.py generate_skip_days`, and read once per process. A date the
file does not cover is worked out with `hdate` a year at a time, so nothing
breaks when the file runs out; the tests fail well before that so it gets
regenerated.
"""

import datetime
import json
from functools import cache
from pathlib import Path

from hdate import HDate
from hdate.htables import HolidayTypes

SKIP_DAYS_FILE = Path(__file__).resolve().parent / "data" / "skip_days.json"
FIRST_YEAR = 2020  # the first class on the site is from 2020
LAST_YEAR = 2036


def _skipped_name(entries):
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
def _year_skips(hebrew_year, any_day):
    """{date: holiday name} for one Hebrew year, straight from `hdate`."""
    by_day = {}
    for holiday, day in HDate(any_day, diaspora=True).get_holidays_for_year():
        by_day.setdefault(day.gdate, []).append(holiday)
    skips = {}
    for day, entries in by_day.items():
        name = _skipped_name(entries)
        if name:
            skips[day] = name
    return skips


def compute_skip_days(first_year=FIRST_YEAR, last_year=LAST_YEAR):
    """{date: holiday name} for the Gregorian years first_year to last_year."""
    start = datetime.date(first_year, 1, 1)
    end = datetime.date(last_year, 12, 31)
    skips = {}
    day = start
    while day <= end:
        hebrew_year = HDate(day, diaspora=True).hdate.year
        skips.update(_year_skips(hebrew_year, day))
        # jump to the next Hebrew year: Rosh Hashana is in September or October
        day += datetime.timedelta(days=200)
    return {d: n for d, n in sorted(skips.items()) if start <= d <= end}


@cache
def _table():
    with open(SKIP_DAYS_FILE, encoding="utf-8") as f:
        data = json.load(f)
    return (
        datetime.date.fromisoformat(data["first"]),
        datetime.date.fromisoformat(data["last"]),
        frozenset(datetime.date.fromisoformat(d) for d in data["days"]),
    )


def is_holiday_skip(day):
    """Whether no class is held on this date for a holiday."""
    first, last, days = _table()
    if first <= day <= last:
        return day in days
    return day in _year_skips(HDate(day, diaspora=True).hdate.year, day)
