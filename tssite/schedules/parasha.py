"""The daily parasha in six parts, Sunday to Friday, Shabbat for review.

Each Shabbat's reading, outside Israel and in Israel, is in
`data/parasha_weeks.json`, written by `manage.py generate_parasha_weeks` from
Hebcal (CC BY 4.0, credited on the page). Nothing calls Hebcal while the site
runs; the tests fail a year before the file runs out.

The rule (Jesse, Nov 19): the week runs Sunday to Friday; day k plays Part k of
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
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from tssite.schedules.days import SHABBAT, DayKind, DayPlan, PartRef
from tssite.schedules.holidays import holiday_name, is_holiday_skip

WEEKS_FILE = Path(__file__).resolve().parent / "data" / "parasha_weeks.json"
FIRST_YEAR = 2020
LAST_YEAR = 2036
DAYS = 6  # Sunday to Friday: one part each
CALENDARS = ("diaspora", "israel")

# The parashot in order, as (sefer, slug) of the site's pages
# (/parasha-study/perakim/<sefer>/<slug>/); Hebcal's parshaNum indexes this.
PARASHOT: tuple[tuple[str, str], ...] = tuple(
    (sefer, slug)
    for sefer, slugs in (
        (
            "bereshit",
            "bereshit noah lech-lecha vayera haye-sarah toledot vayetze vayishlah "
            "vayeshev miketz vayigash vayhi",
        ),
        (
            "shemot",
            "shemot vaera bo beshalah yitro mishpatim teruma tetzave ki-tisa "
            "vayakhel pekude",
        ),
        (
            "vayikra",
            "vayikra tzav shemini tazria metzora aharei-mot kedoshim emor behar "
            "behukotai",
        ),
        (
            "bemidbar",
            "bemidbar naso behaalotecha shelah korah hukat balak pinehas matot masei",
        ),
        (
            "devarim",
            "devarim vaethanan ekev re shofetim ki-tetze ki-tavo nitzavim vayelech "
            "haazinu vezot-haberacha",
        ),
    )
    for slug in slugs.split()
)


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

    def aliyot_for(self, number: int) -> str:
        """The aliyot of day `number`: 1+2, 3, 4, 5, 6, 7."""
        picks = {1: (0, 1), 2: (2,), 3: (3,), 4: (4,), 5: (5,), 6: (6,)}
        return ", ".join(
            self.aliyot[i] for i in picks.get(number, ()) if i < len(self.aliyot)
        )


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
def _by_shabbat(calendar: str) -> dict[datetime.date, Week]:
    data = weeks_file()
    weeks = data.israel if calendar == "israel" else data.diaspora
    return {week.shabbat: week for week in weeks}


def shabbat_of(day: datetime.date) -> datetime.date:
    """The Shabbat that ends the week of `day` (Sunday to Shabbat)."""
    return day + datetime.timedelta(days=(SHABBAT - day.weekday()) % 7)


def week_for(day: datetime.date, calendar: str = "diaspora") -> Week | None:
    """The reading of the week `day` is in, or None outside the file."""
    return _by_shabbat(calendar).get(shabbat_of(day))


def day_number(day: datetime.date) -> int:
    """Sunday 1 ... Friday 6, Shabbat 7."""
    return (day.weekday() + 1) % 7 + 1


def parts_of(week: Week, number: int) -> tuple[PartRef, ...]:
    """Part `number` of each parasha of the week."""
    return tuple(PartRef(sefer, slug, number) for sefer, slug in week.parashot)


def _next_learning_day(day: datetime.date, calendar: str) -> datetime.date | None:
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


def daily_plan(day: datetime.date, calendar: str = "diaspora") -> DayPlan:
    """What the daily parasha has on `day`."""
    week = week_for(day, calendar)
    if week is None:
        return DayPlan(day, DayKind.FINISHED, note="Beyond the calendar file.")
    if week.is_holiday:
        return DayPlan(
            day,
            DayKind.REST,
            reason=(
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
            note=f"Review the week: Parashat {week.name_en}.",
        )
    parts = parts_of(week, number)
    if is_holiday_skip(day, calendar):
        return DayPlan(
            day,
            DayKind.REST,
            parts,
            reason=holiday_name(day, calendar) or ("Yom Tov", "יום טוב"),
            next_day=_next_learning_day(day, calendar),
            note="Catch up on Shabbat.",
        )
    note = "Double parasha: two parts today." if week.is_double else ""
    return DayPlan(day, DayKind.LEARN, parts, note=note)


def weeks_credit() -> str:
    """The credit Hebcal's licence (CC BY 4.0) asks for, shown on the page."""
    return weeks_file().source
