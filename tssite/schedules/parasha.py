"""The daily parasha in six parts, Sunday to Friday, Shabbat for review.

Each Shabbat's reading, outside Israel and in Israel, is in
`data/parasha_weeks.json`, written by `manage.py generate_parasha_weeks` from
Hebcal (CC BY 4.0). Nothing calls Hebcal while the site
runs; the tests fail a year before the file runs out.

The rule: the week runs Sunday to Friday; day k plays Part k of
the six-part Parasha Study recording of the parasha read that Shabbat. Shabbat is
for review: all six parts again. Then the edge cases:

- A double parasha plays Part k of both parashot, so two parts a day.
- A week whose Shabbat is yom tov or chol hamoed has no parasha: it rests.
- A weekday yom tov rests that day ("catch up on Shabbat").
- A parasha without six recorded parts: the page shows the aliyot for the days it
  has no part (`Week.aliyot_for`). The plan never reads the database; it names
  parts, and the page finds their recordings.

This is a calendar-driven schedule in the sense of docs/design/schedule-model.md:
a pure function of the date and the calendar, no start date, pace or pauses.
"""

import datetime
from collections.abc import Callable
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from tssite.schedules.days import DayKind, DayPlan, PartRef
from tssite.schedules.holidays import (
    Calendar,
    holiday_type,
    is_holiday_skip,
)
from tssite.schedules.weekly import SHABBAT, shabbat_of

WEEKS_FILE = Path(__file__).resolve().parent / "data" / "parasha_weeks.json"
FIRST_YEAR = 2020
LAST_YEAR = 2036
DAYS = 6  # Sunday to Friday: one part each
# Hebcal's English name of each book, as the sefer slug of the site's pages
BOOK_SEFER = {
    "Genesis": "bereshit",
    "Exodus": "shemot",
    "Leviticus": "vayikra",
    "Numbers": "bemidbar",
    "Deuteronomy": "devarim",
}

# How the page names a day off for a holiday: (English, Hebrew), by type of day
HOLIDAY_LABELS: dict[str, tuple[str, str]] = {
    "rosh_hashanah": ("Rosh HaShanah", "ראש השנה"),
    "yom_kippur": ("Yom Kippur", "יום כיפור"),
    "sukkot": ("Sukkot", "סוכות"),
    "hol_hamoed_sukkot": ("Hol HaMoed Sukkot", "חול המועד סוכות"),
    "shemini_atzeret": ("Shemini Atzeret", "שמיני עצרת"),
    "simhat_torah": ("Simhat Torah", "שמחת תורה"),
    "pesah": ("Pesah", "פסח"),
    "hol_hamoed_pesah": ("Hol HaMoed Pesah", "חול המועד פסח"),
    "shavuot": ("Shavuot", "שבועות"),
    "purim": ("Purim", "פורים"),
    "tisha_bav": ("Tisha B'Av", "תשעה באב"),
}


def holiday_label(day: datetime.date, calendar: Calendar) -> tuple[str, str] | None:
    """(English, Hebrew) name of the holiday on `day`, if it is one."""
    kind = holiday_type(day, calendar)
    return HOLIDAY_LABELS.get(kind) if kind else None


class Week(BaseModel):
    """One Shabbat's reading in one calendar."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shabbat: datetime.date
    # (sefer, slug) of each parasha read; two for a double; none on a holiday
    parashot: list[tuple[str, str]] = []
    name_en: str = ""
    name_he: str = ""
    haftara_sephardi: str = ""
    haftara_ashkenazi: str = ""
    # The seven aliyot of the reading ("Genesis 44:18-30", ...)
    aliyot: list[str] = []
    holiday_en: str = ""
    holiday_he: str = ""

    @property
    def is_holiday(self) -> bool:
        return not self.parashot

    @property
    def is_double(self) -> bool:
        return len(self.parashot) > 1

    def aliyot_for(self, number: int, sefer_name: Callable[[str], str]) -> str:
        """The aliyot of day `number`: 1+2, 3, 4, 5, 6, 7.

        Hebcal names the book in English ("Genesis 44:18-44:30"); `sefer_name`
        turns the sefer's slug ("bereshit") into the name the site shows."""
        picks = {1: (0, 1), 2: (2,), 3: (3,), 4: (4,), 5: (5,), 6: (6,)}
        names: list[str] = []
        for i in picks.get(number, ()):
            if i >= len(self.aliyot):
                continue
            book, _, verses = self.aliyot[i].partition(" ")
            sefer = BOOK_SEFER.get(book)
            names.append(f"{sefer_name(sefer)} {verses}" if sefer else self.aliyot[i])
        return ", ".join(names)


class WeeksFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    first: datetime.date
    last: datetime.date
    diaspora: list[Week]
    israel: list[Week]


@cache
def weeks_file() -> WeeksFile:
    return WeeksFile.model_validate_json(WEEKS_FILE.read_bytes())


@cache
def _by_shabbat(calendar: Calendar) -> dict[datetime.date, Week]:
    data = weeks_file()
    weeks = data.israel if calendar == "israel" else data.diaspora
    return {week.shabbat: week for week in weeks}


def week_for(day: datetime.date, calendar: Calendar = "diaspora") -> Week | None:
    """The reading of the week `day` is in, or None outside the file."""
    return _by_shabbat(calendar).get(shabbat_of(day))


def day_number(day: datetime.date) -> int:
    """Sunday 1 ... Friday 6, Shabbat 7."""
    return (day.weekday() + 1) % 7 + 1


def parts_of(week: Week, number: int) -> tuple[PartRef, ...]:
    """Part `number` of each parasha of the week."""
    return tuple(PartRef(sefer, slug, number) for sefer, slug in week.parashot)


def _next_learning_day(day: datetime.date, calendar: Calendar) -> datetime.date | None:
    for n in range(1, 30):
        later = day + datetime.timedelta(days=n)
        week = week_for(later, calendar)
        if week is None:
            return None
        if (
            later.weekday() != SHABBAT
            and not week.is_holiday
            and not is_holiday_skip(later, calendar)
        ):
            return later
    return None


def daily_plan(day: datetime.date, calendar: Calendar = "diaspora") -> DayPlan:
    """What the daily parasha has on `day`."""
    week = week_for(day, calendar)
    if week is None:
        return DayPlan(day, DayKind.FINISHED, note="Beyond the calendar file.")
    if week.is_holiday:
        return DayPlan(
            day,
            DayKind.REST,
            reason=holiday_label(week.shabbat, calendar)
            or (
                week.holiday_en.removesuffix(" (on Shabbat)") or "Yom Tov",
                week.holiday_he or "יום טוב",
            ),
            next_day=_next_learning_day(day, calendar),
            note="No weekly parasha this Shabbat: it is a holiday reading.",
        )
    number = day_number(day)
    if number == DAYS + 1:
        return DayPlan(
            day,
            DayKind.REVIEW,
            tuple(ref for k in range(1, DAYS + 1) for ref in parts_of(week, k)),
            reason=("Shabbat", "שבת"),
            next_day=_next_learning_day(day, calendar),
        )
    parts = parts_of(week, number)
    if is_holiday_skip(day, calendar):
        return DayPlan(
            day,
            DayKind.REST,
            parts,
            reason=holiday_label(day, calendar) or ("Yom Tov", "יום טוב"),
            next_day=_next_learning_day(day, calendar),
            note="Catch up on Shabbat.",
        )
    note = "Double parasha: two parts today." if week.is_double else ""
    return DayPlan(day, DayKind.LEARN, parts, note=note)
