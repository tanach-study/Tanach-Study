"""This week's parasha and haftara, and the daily parasha in six parts.

Each Shabbat's reading, outside Israel and in Israel, is in
`data/parasha_weeks.json`, written by `manage.py generate_parasha_weeks` from
Hebcal (CC BY 4.0, credited on the pages). Nothing calls Hebcal while the site
runs; the tests fail a year before the file runs out.

The daily parasha (Jesse, Nov 19): the week runs Sunday to Friday; day k plays
Part k of the six-part Parasha Study recording of the parasha read that
Shabbat. A double parasha plays Part k of both. A parasha without six recorded
parts falls back to the aliyot (1+2, 3, 4, 5, 6, 7) for the days it has no part.
Shabbat is for review. A week whose Shabbat is yom tov (or chol hamoed) has no
parasha and rests; a weekday yom tov rests that day ("catch up on Shabbat").
"""

import datetime
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from tssite.catalog.api import TrackUnit, torah
from tssite.schedules.days import SHABBAT, DayKind, DayPlan
from tssite.schedules.holidays import holiday_name, is_holiday_skip
from tssite.schedules.tracks import Track, register

WEEKS_FILE = Path(__file__).resolve().parent / "data" / "parasha_weeks.json"
FIRST_YEAR = 2020
LAST_YEAR = 2036
DAYS = 6  # Sunday to Friday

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

    @property
    def haftarot(self) -> list[tuple[str, str]]:
        """(custom, haftara), Sephardim first; one line when they agree."""
        if self.haftara_sephardi == self.haftara_ashkenazi:
            return [("", self.haftara_sephardi)] if self.haftara_sephardi else []
        return [
            ("Sephardim", self.haftara_sephardi),
            ("Ashkenazim", self.haftara_ashkenazi),
        ]

    def aliyot_for(self, day_number: int) -> str:
        """The aliyot of day k: 1+2, 3, 4, 5, 6, 7."""
        picks = {1: (0, 1), 2: (2,), 3: (3,), 4: (4,), 5: (5,), 6: (6,)}
        return ", ".join(
            self.aliyot[i] for i in picks[day_number] if i < len(self.aliyot)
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


def day_steps(week: Week, number: int) -> tuple[tuple[TrackUnit, ...], str]:
    """Day k's parts (Part k of each parasha) and a note about the day."""
    steps: list[TrackUnit] = []
    missing = False
    for sefer, slug in week.parashot:
        parts = torah.parasha_parts(sefer, slug)
        if len(parts) >= DAYS or number <= len(parts):
            steps.append(parts[number - 1])
        else:
            missing = True
    notes: list[str] = []
    if week.is_double and len(steps) > 1:
        notes.append("Double parasha: two parts today.")
    if missing or not steps:
        aliyot = week.aliyot_for(number)
        notes.append(
            f"No recorded part for today: read the aliyot ({aliyot})."
            if aliyot
            else "No recorded part for today."
        )
    return tuple(steps), " ".join(notes)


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
        return DayPlan(
            day, DayKind.FINISHED, (), 0, 0, note="Beyond the calendar file."
        )
    number = day_number(day)
    if week.is_holiday:
        return DayPlan(
            day,
            DayKind.REST,
            (),
            0,
            0,
            reason=(week.holiday_en or "Yom Tov", week.holiday_he or "יום טוב"),
            next_day=_next_learning_day(day, calendar),
            note="No weekly parasha this Shabbat: it is a holiday reading.",
        )
    if number == 7:
        steps = tuple(s for k in range(1, DAYS + 1) for s in day_steps(week, k)[0])
        return DayPlan(
            day,
            DayKind.REVIEW,
            steps,
            0,
            0,
            reason=("Shabbat", "שבת"),
            next_day=_next_learning_day(day, calendar),
            note=f"Review the week: Parashat {week.name_en}.",
        )
    steps, note = day_steps(week, number)
    if is_holiday_skip(day, calendar):
        return DayPlan(
            day,
            DayKind.REST,
            steps,
            0,
            0,
            reason=holiday_name(day) or ("Yom Tov", "יום טוב"),
            next_day=_next_learning_day(day, calendar),
            note="Catch up on Shabbat.",
        )
    return DayPlan(day, DayKind.LEARN, steps, 0, 0, note=note)


PARASHA_DAILY = register(
    Track(
        "parasha-daily",
        "Daily Parasha",
        "פרשה יומית",
        "The week's parasha in six parts, Sunday to Friday; Shabbat is for review.",
        ("torah",),
        program="parasha",
        unit_kind="parasha-part",
        day_plan=daily_plan,
        personal=False,
    )
)
