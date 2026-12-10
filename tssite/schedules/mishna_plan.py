"""Mishna in a year (Tanach Study's own plan), Mishna Yomit and own pace.

The year plan (Jesse, Nov 19): each Hebrew year gets one daily number that
finishes all six sedarim that year: count = ceil(mishnayot / learning days),
where the learning days are the year's days less Shabbat and the skip days.
Each learning day is a contiguous run of `count` mishnayot in order. The plan of
a year is stored in `data/mishna_plans.json` once published and never
recomputed mid-year (`manage.py generate_mishna_plans`).

Mishna Yomit (two a day, every day, Shabbat too) is in `data/mishna_yomit.json`,
from Hebcal (CC BY 4.0); the site never calls Hebcal while it runs.
"""

import datetime
import math
import re
from functools import cache
from pathlib import Path

from hdate import HDate
from hdate.converters import hdate_to_jdn, jdn_to_gdate
from hdate.hebrew_date import HebrewDate
from hdate.htables import Months
from pydantic import BaseModel, ConfigDict

from tssite.catalog.api import TrackUnit, mishna
from tssite.library.api import gematriya
from tssite.schedules.days import SHABBAT, DayKind, DayPlan
from tssite.schedules.holidays import holiday_name, is_holiday_skip
from tssite.schedules.tracks import Track, register

DATA = Path(__file__).resolve().parent / "data"
PLANS_FILE = DATA / "mishna_plans.json"
YOMIT_FILE = DATA / "mishna_yomit.json"
FIRST_YEAR, LAST_YEAR = 5781, 5797  # Rosh Hashana 2020 to 2036


_RANGE = re.compile(
    r"^(?P<m1>.+?) (?P<p1>\d+):(?P<n1>\d+)-(?:(?P<m2>[^\d].*?) )?(?:(?P<p2>\d+):)?(?P<n2>\d+)$"
)


class YearPlan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    year: int
    start: datetime.date  # 1 Tishrei
    end: datetime.date  # 29 Elul
    days: int
    shabbatot: int
    holidays: int
    learning_days: int
    total: int
    count: int


class PlansFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total: int
    years: dict[str, YearPlan]


# (masechet slug, perek, mishna) of the first and the last mishna of the day
Ref = tuple[str, int, int]


class YomitDay(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str
    first: Ref
    last: Ref


class YomitFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    first: datetime.date
    last: datetime.date
    days: dict[datetime.date, YomitDay]


def rosh_hashana(year: int) -> datetime.date:
    day: datetime.date = jdn_to_gdate(hdate_to_jdn(HebrewDate(year, Months.TISHREI, 1)))
    return day


def hebrew_year(day: datetime.date) -> int:
    return int(HDate(day).hdate.year)


@cache
def year_learning_days(year: int) -> tuple[datetime.date, ...]:
    """The days of a Hebrew year that are not Shabbat or a skip day."""
    start, end = rosh_hashana(year), rosh_hashana(year + 1)
    days = (start + datetime.timedelta(days=n) for n in range((end - start).days))
    return tuple(d for d in days if d.weekday() != SHABBAT and not is_holiday_skip(d))


def compute_plan(year: int, total: int) -> YearPlan:
    start, end = rosh_hashana(year), rosh_hashana(year + 1)
    all_days = [start + datetime.timedelta(days=n) for n in range((end - start).days)]
    shabbatot = sum(1 for d in all_days if d.weekday() == SHABBAT)
    learning = year_learning_days(year)
    return YearPlan(
        year=year,
        start=start,
        end=end - datetime.timedelta(days=1),
        days=len(all_days),
        shabbatot=shabbatot,
        holidays=len(all_days) - shabbatot - len(learning),
        learning_days=len(learning),
        total=total,
        count=math.ceil(total / len(learning)),
    )


@cache
def plans_file() -> PlansFile:
    return PlansFile.model_validate_json(PLANS_FILE.read_bytes())


def plan_for(year: int) -> YearPlan | None:
    return plans_file().years.get(str(year))


def _sequence() -> tuple[mishna.MishnaRef, ...]:
    # One query; not cached, so a new recording shows at once
    return tuple(mishna.mishna_sequence())


def range_label_he(refs: list[mishna.MishnaRef]) -> str:
    """ "ברכות ג:א – ד:ב": Hebrew letters only, never numerals in the same run."""
    if not refs:
        return ""
    first, last = refs[0], refs[-1]

    def letters(n: int) -> str:
        return gematriya(n).replace("׳", "").replace("״", "")

    def ref(r: mishna.MishnaRef) -> str:
        return f"{letters(r.perek)}:{letters(r.mishna)}"

    start = f"{mishna.hebrew_name(first.masechet)} {ref(first)}"
    if first.masechet != last.masechet:
        return f"{start} – {mishna.hebrew_name(last.masechet)} {ref(last)}"
    if (first.perek, first.mishna) != (last.perek, last.mishna):
        return f"{start} – {ref(last)}"
    return start


def range_label(refs: list[mishna.MishnaRef]) -> str:
    """ "Berachot 3:1–4:2" (or "Berachot 9:5–Peah 1:2")."""
    if not refs:
        return ""
    first, last = refs[0], refs[-1]
    if first.masechet != last.masechet:
        return f"{first.label}–{last.label}"
    if first.perek != last.perek:
        return f"{first.label}–{last.perek}:{last.mishna}"
    if first.mishna != last.mishna:
        return f"{first.label}–{last.mishna}"
    return first.label


def steps_for(refs: list[mishna.MishnaRef]) -> tuple[tuple[TrackUnit, ...], int]:
    """One step per recording (a recording of several mishnayot plays once),
    and how many of the mishnayot have no recording yet."""
    steps: list[TrackUnit] = []
    seen: set[int] = set()
    missing = 0
    for ref in refs:
        if ref.recording_id is None or ref.unit_id is None:
            missing += 1
            continue
        if ref.recording_id not in seen:
            seen.add(ref.recording_id)
            steps.append(
                TrackUnit(unit_id=ref.unit_id, recording_ids=(ref.recording_id,))
            )
    return tuple(steps), missing


def _note(refs: list[mishna.MishnaRef], missing: int) -> str:
    text = f"{len(refs)} mishnayot today: {range_label(refs)}."
    if missing:
        text += f" {missing} without a recording yet (text only; recording coming)."
    return text


def year_day(day: datetime.date) -> tuple[YearPlan, list[mishna.MishnaRef]] | None:
    """The plan of `day`'s year and the day's mishnayot, if it is a learning day."""
    plan = plan_for(hebrew_year(day))
    if plan is None:
        return None
    learning = year_learning_days(plan.year)
    if day not in learning:
        return plan, []
    index = learning.index(day)
    sequence = _sequence()
    return plan, list(sequence[index * plan.count : (index + 1) * plan.count])


def year_plan_day(day: datetime.date, calendar: str = "diaspora") -> DayPlan:
    """Mishna in a year: the shared plan (its skip days are those outside
    Israel, so everyone is on the same mishna)."""
    found = year_day(day)
    if found is None:
        return DayPlan(
            day, DayKind.FINISHED, (), 0, 0, note="No plan for this year yet."
        )
    plan, refs = found
    learning = year_learning_days(plan.year)
    done = min(plan.total, sum(1 for d in learning if d < day) * plan.count)
    if not refs:
        if day in learning:  # past the end of the sequence
            return DayPlan(day, DayKind.FINISHED, (), plan.total, plan.total)
        later = next((d for d in learning if d > day), None)
        reason = (
            ("Shabbat", "שבת")
            if day.weekday() == SHABBAT
            else (holiday_name(day) or ("Yom Tov", "יום טוב"))
        )
        return DayPlan(
            day, DayKind.REST, (), done, plan.total, reason=reason, next_day=later
        )
    steps, missing = steps_for(refs)
    return DayPlan(
        day, DayKind.LEARN, steps, done, plan.total, note=_note(refs, missing)
    )


@cache
def yomit_file() -> YomitFile:
    return YomitFile.model_validate_json(YOMIT_FILE.read_bytes())


def refs_between(first: Ref, last: Ref) -> list[mishna.MishnaRef]:
    sequence = _sequence()
    keys = [(r.masechet, r.perek, r.mishna) for r in sequence]
    try:
        start, end = keys.index(first), keys.index(last)
    except ValueError:
        return []
    return list(sequence[start : end + 1])


def yomit_refs(day: datetime.date) -> list[mishna.MishnaRef]:
    entry = yomit_file().days.get(day)
    return refs_between(entry.first, entry.last) if entry else []


def yomit_day(day: datetime.date, calendar: str = "diaspora") -> DayPlan:
    """Mishna Yomit (Hebcal): two a day, every day."""
    entry = yomit_file().days.get(day)
    if entry is None:
        return DayPlan(
            day, DayKind.FINISHED, (), 0, 0, note="Beyond the calendar file."
        )
    refs = refs_between(entry.first, entry.last)
    steps, missing = steps_for(refs)
    return DayPlan(day, DayKind.LEARN, steps, 0, 0, note=_note(refs, missing))


def parse_hebcal_range(title: str) -> tuple[Ref, Ref] | None:
    """ "Negaim 1:6-2:1" or "Berakhot 9:5-Peah 1:1" as two (slug, perek, mishna)."""
    match = _RANGE.match(title)
    if not match:
        return None
    first_name = match["m1"]
    last_name = match["m2"] or first_name
    if first_name not in mishna.ENGLISH_NAMES or last_name not in mishna.ENGLISH_NAMES:
        return None
    p1, n1, n2 = int(match["p1"]), int(match["n1"]), int(match["n2"])
    p2 = int(match["p2"]) if match["p2"] else p1
    return (mishna.ENGLISH_NAMES[first_name], p1, n1), (
        mishna.ENGLISH_NAMES[last_name],
        p2,
        n2,
    )


def own_units() -> list[TrackUnit]:
    """Own pace: one step per mishna that has a recording."""
    steps: list[TrackUnit] = []
    seen: set[int] = set()
    for ref in _sequence():
        if ref.recording_id is None or ref.unit_id is None or ref.recording_id in seen:
            continue
        seen.add(ref.recording_id)
        steps.append(TrackUnit(unit_id=ref.unit_id, recording_ids=(ref.recording_id,)))
    return steps


MISHNA_YEAR = register(
    Track(
        "mishna-year",
        "Mishna in a year",
        "משנה בשנה",
        "All six sedarim in one Hebrew year, one simple daily number.",
        ("mishna",),
        program="mishna",
        unit_kind="mishna",
        day_plan=year_plan_day,
        personal=False,
    )
)
MISHNA_YOMIT = register(
    Track(
        "mishna-yomit",
        "Mishna Yomit",
        "משנה יומית",
        "Two mishnayot a day, every day (the worldwide Mishna Yomit cycle).",
        ("mishna",),
        program="mishna",
        unit_kind="mishna",
        day_plan=yomit_day,
        personal=False,
    )
)
MISHNA_OWN = register(
    Track(
        "mishna-own",
        "Mishna at your own pace",
        "משנה",
        "The Mishna in order, as many mishnayot a day as you choose.",
        ("mishna",),
        program="mishna",
        unit_kind="mishna",
        unit_source=own_units,
    )
)
