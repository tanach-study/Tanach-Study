"""Mishna in a year: every mishna, in order, from a learner's own start date.

The plan is a pure function of a start date, a daily amount and the learner's
`SkipRules`: day k of the plan (counting only the days it does not skip) brings
mishnayot k * per_day up to (k + 1) * per_day. Nothing but those three is stored
(`MishnaYear`). The daily amount is either the learner's own or, by default, the
smallest one that ends the whole Mishna within a year of the start date.

The units are mishnayot from the Mishna text (`tssite/library/data/mishna/`), in
the order of the sedarim and of the masechtot within each, not recordings: the
page links each day to the perek pages, which find the recordings.
"""

import datetime
from dataclasses import dataclass
from functools import cache

from tssite.library.api import texts
from tssite.schedules.holidays import SkipRules

SEDARIM: tuple[tuple[str, str], ...] = (
    ("zeraim", "Zeraim"),
    ("moed", "Moed"),
    ("nashim", "Nashim"),
    ("nezikin", "Nezikin"),
    ("kadashim", "Kodashim"),
    ("taharot", "Taharot"),
)
MAX_PER_DAY = 60
# A year from the start date: the plan ends on or before the day before its
# anniversary.
YEAR_DAYS = 365


@dataclass(frozen=True)
class MishnaRef:
    """One mishna: masechet `masechet` of seder `seder`, perek and mishna numbers."""

    seder: str
    masechet: str
    perek: int
    mishna: int


@dataclass(frozen=True)
class MishnaRange:
    """Consecutive mishnayot of one perek, for display: "Berachot 1:1-5"."""

    seder: str
    masechet: str
    perek: int
    first: int
    last: int

    @property
    def masechet_title(self) -> str:
        return self.masechet.replace("-", " ").title()

    @property
    def label(self) -> str:
        span = (
            f"{self.first}" if self.first == self.last else f"{self.first}–{self.last}"
        )
        return f"{self.masechet_title} {self.perek}:{span}"

    @property
    def url(self) -> str:
        return f"/mishna-study/perek/{self.seder}/{self.masechet}/{self.perek}/"


@dataclass(frozen=True)
class MishnaDay:
    day: datetime.date
    # Today's mishnayot, grouped by perek; empty on a day off
    ranges: tuple[MishnaRange, ...]
    # Why there is nothing today ("Shabbat: no mishnayot today"); "" otherwise
    note: str = ""
    # How far through the Mishna the plan is after today (0 to 100)
    percent: int = 0


@cache
def all_mishnayot() -> tuple[MishnaRef, ...]:
    """Every mishna in order: the sedarim, their masechtot, perakim and mishnayot."""
    refs: list[MishnaRef] = []
    for seder, _title in SEDARIM:
        for masechet, book in texts.load_text_file("mishna", seder).items():
            for perek, mishnayot in enumerate(book.hebrew, start=1):
                refs.extend(
                    MishnaRef(seder, masechet, perek, n)
                    for n in range(1, len(mishnayot) + 1)
                )
    return tuple(refs)


def group(refs: tuple[MishnaRef, ...]) -> tuple[MishnaRange, ...]:
    """Consecutive mishnayot of the same perek as one range each."""
    ranges: list[MishnaRange] = []
    for ref in refs:
        last = ranges[-1] if ranges else None
        if (
            last is not None
            and (last.seder, last.masechet, last.perek)
            == (ref.seder, ref.masechet, ref.perek)
            and last.last + 1 == ref.mishna
        ):
            ranges[-1] = MishnaRange(
                last.seder, last.masechet, last.perek, last.first, ref.mishna
            )
        else:
            ranges.append(
                MishnaRange(ref.seder, ref.masechet, ref.perek, ref.mishna, ref.mishna)
            )
    return tuple(ranges)


def learning_days(start: datetime.date, end: datetime.date, rules: SkipRules) -> int:
    """How many days from `start` up to (not including) `end` the rules do not skip."""
    count = 0
    day = start
    while day < end:
        if not rules.skips(day):
            count += 1
        day += datetime.timedelta(days=1)
    return count


def year_pace(start: datetime.date, rules: SkipRules) -> int:
    """The smallest daily amount that ends the Mishna within a year of `start`."""
    days = learning_days(start, start + datetime.timedelta(days=YEAR_DAYS), rules)
    total = len(all_mishnayot())
    return min(MAX_PER_DAY, -(-total // max(1, days)))


def end_date(start: datetime.date, per_day: int, rules: SkipRules) -> datetime.date:
    """The day the plan learns the last mishna."""
    needed = -(-len(all_mishnayot()) // per_day)
    day, count = start, 0
    while True:
        if not rules.skips(day):
            count += 1
            if count == needed:
                return day
        day += datetime.timedelta(days=1)


def plan_for(
    day: datetime.date, start: datetime.date, per_day: int, rules: SkipRules
) -> MishnaDay:
    """What the plan learns on `day`."""
    if day < start:
        return MishnaDay(day, (), f"Starts {start:%A, %B} {start.day}")
    refs = all_mishnayot()
    first = learning_days(start, day, rules) * per_day
    if first >= len(refs):
        return MishnaDay(day, (), "You have finished the Mishna. Mazal tov!", 100)
    done = min(len(refs), first + per_day)
    percent = done * 100 // len(refs)
    if rules.skips(day):
        return MishnaDay(day, (), "No mishnayot today", first * 100 // len(refs))
    return MishnaDay(day, group(refs[first:done]), "", percent)
