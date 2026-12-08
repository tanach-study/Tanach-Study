"""A Chidon HaTanach prep track (S19, spec 77): the perakim of the USA Chidon
syllabus, in the syllabus's order, one a learning day by default.

The syllabus is `data/chidon_<year>.json`, copied from chidonusa.com/syllabus
and marked `verified: false` until a person checks it. Like every walked
track, it skips שבת and יום טוב. A perek with no Tanach Study class yet has no
step (Shemot is taught by parasha, so its perakim join once they are in the
catalog). Hidden while CHIDON_TRACK_ENABLED is off; partnering with R. Nathan
Dweck on Chidon prep is D-26.
"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from django.conf import settings
from pydantic import BaseModel, ConfigDict

from tssite.catalog.api import TrackUnit, track_units
from tssite.library.api import BOOKS, Unit
from tssite.schedules.tracks import Track, register

CHIDON_YEAR = 2027
DATA = Path(__file__).parent / "data"
CHIDON_PREFIX = "chidon-"
_FILES = {book.key: book.file for book in BOOKS}


class _Division(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    name: str
    hebrew: str
    books: list[tuple[str, str]]


class _Syllabus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int
    name: str
    source: str
    read_on: str
    verified: bool
    verify_note: str
    finals: str
    divisions: list[_Division]


@dataclass(frozen=True)
class ChidonDivision:
    key: str
    name: str
    hebrew: str
    # (sefer, perakim) in the syllabus's order
    books: tuple[tuple[str, tuple[int, ...]], ...]

    def perakim_of(self, sefer: str) -> tuple[int, ...]:
        for slug, perakim in self.books:
            if slug == sefer:
                return perakim
        return ()


@dataclass(frozen=True)
class ChidonSyllabus:
    year: int
    name: str
    source: str
    verified: bool
    finals: str
    divisions: tuple[ChidonDivision, ...]


def chapters(spec: str, sefer: str) -> tuple[int, ...]:
    """ "1-24,30-34,40" or "all" as perek numbers."""
    if spec.strip() == "all":
        return tuple(range(1, CHAPTER_COUNTS.get(sefer, 0) + 1))
    found: list[int] = []
    for part in spec.split(","):
        first, _, last = part.strip().partition("-")
        found += range(int(first), int(last or first) + 1)
    return tuple(found)


# The perakim in each sefer of the syllabus (for "all")
CHAPTER_COUNTS = {
    "shemot": 40,
    "melachim1": 22,
    "melachim2": 25,
    "yonah": 4,
    "amos": 9,
    "ovadia": 1,
    "michah": 7,
    "esther": 10,
}


@cache
def syllabus(year: int = CHIDON_YEAR) -> ChidonSyllabus | None:
    path = DATA / f"chidon_{year}.json"
    if not path.is_file():
        return None
    raw = _Syllabus.model_validate(json.loads(path.read_text(encoding="utf-8")))
    return ChidonSyllabus(
        year=raw.year,
        name=raw.name,
        source=raw.source,
        verified=raw.verified,
        finals=raw.finals,
        divisions=tuple(
            ChidonDivision(
                key=d.key,
                name=d.name,
                hebrew=d.hebrew,
                books=tuple((sefer, chapters(spec, sefer)) for sefer, spec in d.books),
            )
            for d in raw.divisions
        ),
    )


def division(key: str, year: int = CHIDON_YEAR) -> ChidonDivision | None:
    found = syllabus(year)
    if found is None:
        return None
    return next((d for d in found.divisions if d.key == key), None)


def chidon_units(key: str, year: int = CHIDON_YEAR) -> list[TrackUnit]:
    """The steps of a division's track: each syllabus perek that has a class."""
    wanted = division(key, year)
    if wanted is None:
        return []
    steps: list[TrackUnit] = []
    for sefer, perakim in wanted.books:
        corpus = _FILES.get(sefer)
        if corpus is None:
            continue
        units = track_units((corpus,), book=sefer)
        slugs = dict(
            Unit.objects.filter(pk__in=[u.unit_id for u in units]).values_list(
                "pk", "slug"
            )
        )
        by_perek = {
            int(slugs[u.unit_id]): u
            for u in units
            if str(slugs.get(u.unit_id, "")).isdecimal()
        }
        steps += [by_perek[n] for n in perakim if n in by_perek]
    return steps


def chidon_enabled() -> bool:
    return bool(settings.CHIDON_TRACK_ENABLED)


def _track(key: str, name: str, hebrew: str) -> Track:
    found = syllabus()
    finals = found.finals if found else ""
    return Track(
        f"{CHIDON_PREFIX}{CHIDON_YEAR}-{key}",
        f"Chidon {CHIDON_YEAR}: {name}",
        f"חידון התנ״ך {CHIDON_YEAR}: {hebrew}",
        "The perakim of the USA Chidon HaTanach syllabus in order, one each "
        f"learning day, to finish before the National Finals ({finals}).",
        ("torah", "neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim"),
        unit_source=lambda: chidon_units(key),
        note=(
            "Perakim without a Tanach Study class yet are left out. The syllabus "
            "is from chidonusa.com; check it there."
        ),
        enabled=chidon_enabled,
    )


CHIDON_MIDDLE = register(_track("middle", "middle school", "חטיבת ביניים"))
CHIDON_HIGH = register(_track("high", "high school", "תיכון"))
