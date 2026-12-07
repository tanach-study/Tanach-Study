"""Import a teacher's public podcast feed as Recordings (specs 15 and 16).

Each source names its feed, the setting that allows writing (OFF until the
teacher's permission, decision D-10), the series its recordings go in (listed
after Jesse's own, the default voice), and how an item's title maps to a place
in the library. `--dry-run` only reads and reports.
"""

import datetime
import email.utils
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import urllib3
from django.db import transaction

from tssite.catalog import mishna, talmud
from tssite.library.api import Corpus, Part, Series, Unit
from tssite.media.api import Recording
from tssite.people.api import Teacher

USER_AGENT = "TanachStudy-import/1.0 (+https://tanachstudy.com)"


@dataclass(frozen=True)
class FeedItem:
    title: str
    description: str
    audio_url: str
    published: datetime.datetime | None


@dataclass(frozen=True)
class Place:
    """Where a recording goes: corpus / group / book / unit / part slugs."""

    corpus: str
    group: str
    book: str
    unit: str
    part: str
    label: str


@dataclass(frozen=True)
class TeacherName:
    title: str
    fname: str
    lname: str


@dataclass(frozen=True)
class Source:
    key: str
    setting: str
    feed_url: str
    corpus: str
    series_slug: str
    series_title: str
    teacher: TeacherName
    # an item is kept only if its title or description has one of these
    names: tuple[str, ...]
    place: Callable[[FeedItem], Place | None]
    # second voices are listed after the default (Jesse's) recordings
    series_sequence: int = 900


@dataclass(frozen=True)
class Planned:
    item: FeedItem
    place: Place | None
    reason: str  # "new", "exists", "not this teacher", "no match"


@dataclass(frozen=True)
class Result:
    created: int
    existing: int
    no_unit: tuple[str, ...]


class Fetcher(Protocol):
    def get(self, url: str) -> bytes: ...


class Urllib3Fetcher:
    def __init__(self, timeout: float = 20.0) -> None:
        self._pool = urllib3.PoolManager(
            headers={"User-Agent": USER_AGENT},
            timeout=urllib3.Timeout(total=timeout),
            retries=urllib3.Retry(total=2, redirect=5),
        )

    def get(self, url: str) -> bytes:
        response = self._pool.request("GET", url)
        if response.status >= 400:
            msg = f"{url}: HTTP {response.status}"
            raise OSError(msg)
        return bytes(response.data)


def _text(element: ET.Element, tag: str) -> str:
    found = element.find(tag)
    return (found.text or "").strip() if found is not None else ""


def parse_feed(data: bytes) -> list[FeedItem]:
    """The items of an RSS 2.0 feed. Python's expat refuses external entities
    and (since 3.13's expat 2.6) entity expansion attacks; the feeds come only
    from the fixed hosts in SOURCES."""
    root = ET.fromstring(data)
    items: list[FeedItem] = []
    for node in root.iter("item"):
        enclosure = node.find("enclosure")
        url = enclosure.get("url", "") if enclosure is not None else ""
        date_text = _text(node, "pubDate")
        published = None
        if date_text:
            try:
                published = email.utils.parsedate_to_datetime(date_text)
            except (TypeError, ValueError):
                published = None
        items.append(
            FeedItem(
                title=_text(node, "title"),
                description=_text(node, "description"),
                audio_url=url,
                published=published,
            )
        )
    return items


_DAILY_MISHNA = re.compile(
    r"Daily Mishna\s*#\s*\d+\b.*?(?P<name>[A-Z][A-Za-z' ]*?)\s+(?P<perek>\d+)\s*[:.]\s*(?P<mishna>\d+)\b"
)


def dana_place(item: FeedItem) -> Place | None:
    """ "Daily Mishna #91 Peah 5:4" -> mishna / zeraim / peah / 5 / 4."""
    match = _DAILY_MISHNA.search(item.title)
    if not match:
        return None
    name = match["name"]
    # the name may follow other words ("#91 - Peah"); try the longest tail first
    words = name.split()
    slug = next(
        (
            found
            for i in range(len(words))
            if (found := mishna.slug_for_name(" ".join(words[i:]))) is not None
        ),
        None,
    )
    if slug is None:
        return None
    seder = mishna.seder_of(slug)
    if seder is None:
        return None
    perek, number = int(match["perek"]), int(match["mishna"])
    return Place(
        "mishna",
        seder,
        slug,
        str(perek),
        str(number),
        f"{mishna.HEBREW_NAMES.get(slug, slug)} {perek}:{number}",
    )


DANA = Source(
    key="dana",
    setting="IMPORT_DANA",
    feed_url="https://anchor.fm/s/1101dde48/podcast/rss",
    corpus="mishna",
    series_slug="dana",
    series_title="R. Joseph Dana's Daily Mishna",
    teacher=TeacherName("R.", "Joseph", "Dana"),
    names=("Dana",),
    place=dana_place,
)


def _talmud_names() -> dict[str, talmud.Masechet]:
    names: dict[str, talmud.Masechet] = {}
    for m in talmud.MASECHTOT:
        for name in (m.title, m.daf_yomi, m.archive, m.slug, m.sefaria):
            names[re.sub(r"[^a-z]", "", name.lower())] = m
    return names


_DAF = re.compile(r"^(?P<name>[A-Za-z' -]+?)\s+daf\s+(?P<daf>\d+)\b", re.IGNORECASE)
SOFFER_SKIP = ("rashi", "shemirat", "shmirat")


def soffer_place(item: FeedItem) -> Place | None:
    """ "Arachin daf 2" -> talmud / kadashim / arachin / 2; Rashi and Shemirat
    Halashon episodes are skipped."""
    if any(word in item.title.lower() for word in SOFFER_SKIP):
        return None
    match = _DAF.match(item.title.strip())
    if not match:
        return None
    masechet = _talmud_names().get(re.sub(r"[^a-z]", "", match["name"].lower()))
    if masechet is None:
        return None
    daf = int(match["daf"])
    return Place(
        "talmud", masechet.seder, masechet.slug, str(daf), "", f"{masechet.title} {daf}"
    )


SOFFER = Source(
    key="soffer",
    setting="IMPORT_SOFFER",
    feed_url="https://feeds.soundcloud.com/users/soundcloud:users:1044681742/sounds.rss",
    corpus="talmud",
    series_slug="soffer",
    series_title="R. Joey Soffer's Daf Yomi",
    teacher=TeacherName("R.", "Joey", "Soffer"),
    names=(),  # his own feed: every episode is his
    place=soffer_place,
)

SOURCES: dict[str, Source] = {DANA.key: DANA, SOFFER.key: SOFFER}


def register_source(source: Source) -> Source:
    SOURCES[source.key] = source
    return source


def plan(source: Source, items: list[FeedItem]) -> list[Planned]:
    known = set(
        Recording.objects.filter(
            audio_url__in=[i.audio_url for i in items if i.audio_url]
        ).values_list("audio_url", flat=True)
    )
    planned: list[Planned] = []
    for item in items:
        text = f"{item.title}\n{item.description}"
        if source.names and not any(name in text for name in source.names):
            planned.append(Planned(item, None, "not this teacher"))
            continue
        place = source.place(item)
        if place is None or not item.audio_url:
            planned.append(Planned(item, None, "no match"))
        elif item.audio_url in known:
            planned.append(Planned(item, place, "exists"))
        else:
            planned.append(Planned(item, place, "new"))
    return planned


@transaction.atomic
def write(source: Source, planned: list[Planned]) -> Result:
    """Create the "new" recordings. A missing Part (a mishna the site has only as
    a whole perek) is created in its unit; a missing unit is reported, not made."""
    corpus = Corpus.objects.get(key=source.corpus)
    series, _ = Series.objects.get_or_create(
        corpus=corpus,
        slug=source.series_slug,
        defaults={"title": source.series_title, "sequence": source.series_sequence},
    )
    teacher = Teacher.objects.filter(
        fname=source.teacher.fname, lname=source.teacher.lname
    ).first() or Teacher.objects.create(
        title=source.teacher.title,
        fname=source.teacher.fname,
        lname=source.teacher.lname,
        short_bio="",
        long_bio="",
    )
    created, existing = 0, 0
    no_unit: list[str] = []
    for entry in planned:
        place = entry.place
        if entry.reason == "exists":
            existing += 1
        if entry.reason != "new" or place is None:
            continue
        unit = Unit.objects.filter(
            book__group__corpus=corpus,
            book__group__slug=place.group,
            book__slug=place.book,
            slug=place.unit,
        ).first()
        if unit is None:
            no_unit.append(entry.item.title)
            continue
        part, _ = Part.objects.get_or_create(
            unit=unit, slug=place.part, defaults={"title": place.label}
        )
        Recording.objects.create(
            part=part,
            series=series,
            teacher=teacher,
            audio_url=entry.item.audio_url,
            date=entry.item.published,
        )
        created += 1
    return Result(created, existing, tuple(no_unit))
