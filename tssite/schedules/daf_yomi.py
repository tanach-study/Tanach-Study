"""Daf Yomi: the worldwide daf of the day, as Hebcal gives it.

Every learner of Daf Yomi learns the same daf on the same day, Shabbat and yom tov
included, in Israel and outside it. The cycle is in `data/daf_yomi.json`, written by
`manage.py generate_daf_yomi` from Hebcal (CC BY 4.0) as runs of consecutive dapim
("Temurah 2 to 34 from 2026-12-22"). Nothing calls Hebcal while the site runs: the
file is read once per process.

A cycle is 2,711 days long and repeats exactly, so a date the file does not cover is
moved by whole cycles into it. The tests fail a year before the file runs out, so it
gets regenerated with Hebcal's own answer.

Hebcal counts Kinnim, Tamid and Middot as dapim 23 to 37 of Meilah's cycle, and so
does the file: the masechet is the one Hebcal names.
"""

import datetime
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict

DAF_YOMI_FILE = Path(__file__).resolve().parent / "data" / "daf_yomi.json"
FIRST_YEAR = 2020
LAST_YEAR = 2036
CYCLE_DAYS = 2711
CREDIT = "Daf Yomi data: Hebcal.com (CC BY 4.0)"


class Run(BaseModel):
    """Consecutive dapim of one masechet, one a day from `start`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start: datetime.date
    masechet: str  # Hebcal's English name ("Temurah", "Baba Kamma")
    hebrew: str  # its Hebrew name ("תמורה")
    first: int
    last: int

    @property
    def end(self) -> datetime.date:
        return self.start + datetime.timedelta(days=self.last - self.first)


class DafYomiFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    first: datetime.date
    last: datetime.date
    runs: list[Run]


@dataclass(frozen=True)
class DafYomi:
    """The day's daf: the masechet as Hebcal names it, in English and Hebrew."""

    day: datetime.date
    masechet: str
    hebrew: str
    daf: int

    @property
    def label(self) -> str:
        return f"{self.masechet} {self.daf}"

    @property
    def hebrew_label(self) -> str:
        return f"{self.hebrew} {hebrew_number(self.daf)}"


_ONES = "אבגדהוזחט"
_TENS = "יכלמנסעפצ"
_HUNDREDS = "קרשת"


def hebrew_number(number: int) -> str:
    """A daf number in Hebrew letters, as a daf is named (כ״ג, קט״ז, ט״ו)."""
    letters = ""
    hundreds, rest = divmod(number, 100)
    while hundreds > 4:
        letters += _HUNDREDS[3]
        hundreds -= 4
    if hundreds:
        letters += _HUNDREDS[hundreds - 1]
    if rest in (15, 16):  # written ט״ו and ט״ז, never with the Name
        letters += "ט" + _ONES[rest - 10]
    else:
        tens, ones = divmod(rest, 10)
        if tens:
            letters += _TENS[tens - 1]
        if ones:
            letters += _ONES[ones - 1]
    if len(letters) == 1:
        return letters + "׳"
    return letters[:-1] + "״" + letters[-1]


@cache
def load() -> DafYomiFile:
    return DafYomiFile.model_validate_json(DAF_YOMI_FILE.read_bytes())


def _in_file(day: datetime.date, data: DafYomiFile) -> datetime.date:
    """`day`, moved by whole cycles until the file's runs cover it."""
    first, last = data.runs[0].start, data.runs[-1].end
    cycle = datetime.timedelta(days=CYCLE_DAYS)
    while day < first:
        day += cycle
    while day > last:
        day -= cycle
    return day


def daf_yomi(day: datetime.date) -> DafYomi:
    """The worldwide daf of `day`."""
    data = load()
    lookup = _in_file(day, data)
    for run in data.runs:
        if run.start <= lookup <= run.end:
            daf = run.first + (lookup - run.start).days
            return DafYomi(day, run.masechet, run.hebrew, daf)
    raise ValueError(f"{DAF_YOMI_FILE.name} has a gap at {lookup}")
