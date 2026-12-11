"""This week's parasha: the reading of the Shabbat that ends the week.

`hdate` knows which parasha (or two, joined) is read on a Shabbat; the table below
maps its numbering to the sefer and slug of the site's pages
(/parasha-study/perakim/<sefer>/<slug>/). The slugs are the ones Jesse's
`tssite/schedules/parasha.py` (PR #275) uses.
"""

import datetime
from dataclasses import dataclass

from hdate import HDate
from hdate.htables import PARASHAOT

_SEFARIM: tuple[tuple[str, str], ...] = (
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
        "vayikra tzav shemini tazria metzora aharei-mot kedoshim emor behar behukotai",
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

# (sefer, slug) of each parasha, in order: hdate's number n is PARASHOT[n - 1]
PARASHOT: tuple[tuple[str, str], ...] = tuple(
    (sefer, slug) for sefer, slugs in _SEFARIM for slug in slugs.split()
)

# hdate's numbers 55 to 61: the parashot read together, as 1-based indexes of
# PARASHOT's two slugs
_SLUG = {slug: i for i, (_, slug) in enumerate(PARASHOT)}
_DOUBLES: dict[int, tuple[str, str]] = {
    55: ("vayakhel", "pekude"),
    56: ("tazria", "metzora"),
    57: ("aharei-mot", "kedoshim"),
    58: ("behar", "behukotai"),
    59: ("hukat", "balak"),
    60: ("matot", "masei"),
    61: ("nitzavim", "vayelech"),
}
SHABBAT = 5  # datetime.date.weekday()


@dataclass(frozen=True)
class WeeklyParasha:
    shabbat: datetime.date
    name_en: str
    name_he: str
    # (sefer, slug) of each parasha read; two for a double
    parashot: tuple[tuple[str, str], ...]


def shabbat_of(day: datetime.date) -> datetime.date:
    """The Shabbat that ends the week (Sunday to Shabbat) `day` is in."""
    return day + datetime.timedelta(days=(SHABBAT - day.weekday()) % 7)


def _hebrew_name(number: int) -> str:
    return str(PARASHAOT[number].hebrew)


def parasha_of_week(day: datetime.date, diaspora: bool = True) -> WeeklyParasha | None:
    """The parasha read on the Shabbat of `day`'s week, or None when that Shabbat
    has a holiday reading instead."""
    shabbat = shabbat_of(day)
    number = HDate(shabbat, diaspora=diaspora).get_reading()
    if number <= 0 or number >= len(PARASHAOT):
        return None
    if number in _DOUBLES:
        slugs = _DOUBLES[number]
        parashot = tuple(PARASHOT[_SLUG[slug]] for slug in slugs)
    else:
        parashot = (PARASHOT[number - 1],)
    names = PARASHAOT[number]
    return WeeklyParasha(
        shabbat=shabbat,
        name_en=names.english,
        name_he=_hebrew_name(number),
        parashot=parashot,
    )
