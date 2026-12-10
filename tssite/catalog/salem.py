"""R. Joseph Salem's Daf Yomi archive on the Internet Archive (permission
confirmed Nov 19): 2,311 recordings, Berachot 2 to Menachot 110 (and Chullin
2-6), ids rabbi-joseph-salem-daf-yomi-<masechet>-<daf>.

`data/salem_archive.json` lists each item with its MP3 file name as the
archive's metadata gives it (never guessed); `import_salem_archive --refresh`
rebuilds it. The import creates the Book/Unit/Part rows it needs and one
Recording per item (series "salem-archive", `audio_url` on archive.org).
"""

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import urllib3
from django.db import transaction
from pydantic import BaseModel, ConfigDict

from tssite.library.api import Book, BookGroup, Corpus, Part, Series, Unit
from tssite.media.api import Recording
from tssite.people.api import Teacher

from . import talmud

DATA_FILE = Path(__file__).resolve().parent / "data" / "salem_archive.json"
PREFIX = "rabbi-joseph-salem-daf-yomi-"
_ID = re.compile(rf"^{PREFIX}(?P<masechet>[a-z-]+)-(?P<daf>\d+)$")
SEARCH_URL = (
    "https://archive.org/advancedsearch.php?q=creator%3A%28%22Rabbi+Joseph+Salem%22%29"
    "&fl%5B%5D=identifier&rows=5000&output=json"
)
USER_AGENT = "TanachStudy-import/1.0 (+https://tanachstudy.com)"
# The archive's own gaps (recordings that were never uploaded)
KNOWN_GAPS = (("shabbat", 37), ("shabbat", 41), ("eruvin", 41))
LAST = ("menahot", 110)


class Item(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    file: str


class ArchiveFile(BaseModel):
    source: str
    items: list[Item]


@dataclass(frozen=True)
class Mapped:
    item: Item
    masechet: talmud.Masechet
    daf: int

    @property
    def url(self) -> str:
        return f"https://archive.org/download/{self.item.id}/{self.item.file}"


@dataclass(frozen=True)
class Report:
    mapped: list[Mapped]
    unmapped: list[str]  # archive masechet names with no site masechet
    gaps: list[tuple[str, int]]  # dapim up to Menachot 110 with no item


def load() -> ArchiveFile:
    return ArchiveFile.model_validate_json(DATA_FILE.read_bytes())


def report(items: list[Item]) -> Report:
    mapped: list[Mapped] = []
    unmapped: set[str] = set()
    for item in items:
        match = _ID.match(item.id)
        if not match:
            unmapped.add(item.id)
            continue
        masechet = talmud.BY_ARCHIVE.get(match["masechet"])
        if masechet is None:
            unmapped.add(match["masechet"])
            continue
        mapped.append(Mapped(item, masechet, int(match["daf"])))
    have = {(m.masechet.slug, m.daf) for m in mapped}
    gaps: list[tuple[str, int]] = []
    for masechet in talmud.MASECHTOT:
        last = LAST[1] if masechet.slug == LAST[0] else masechet.last_daf
        gaps += [
            (masechet.slug, d)
            for d in range(2, last + 1)
            if (masechet.slug, d) not in have
        ]
        if masechet.slug == LAST[0]:
            break
    return Report(mapped, sorted(unmapped), gaps)


@dataclass(frozen=True)
class Written:
    created: int
    existing: int


@transaction.atomic
def write(mapped: list[Mapped]) -> Written:
    """Create what is missing; safe to run again (matches on `audio_url`)."""
    corpus, _ = Corpus.objects.get_or_create(key="talmud")
    series, _ = Series.objects.get_or_create(
        corpus=corpus,
        slug=talmud.SALEM_SERIES,
        defaults={"title": "R. Joseph Salem's Daf Yomi archive", "sequence": 0},
    )
    teacher = Teacher.objects.filter(fname="Joseph", lname="Salem").first()
    if teacher is None:
        teacher = Teacher.objects.create(
            title="R.", fname="Joseph", lname="Salem", short_bio="", long_bio=""
        )
    known = set(
        Recording.objects.filter(series=series).values_list("audio_url", flat=True)
    )
    order = {m.slug: i for i, m in enumerate(talmud.MASECHTOT)}
    created = 0
    for entry in mapped:
        if entry.url in known:
            continue
        masechet = entry.masechet
        group, _ = BookGroup.objects.get_or_create(corpus=corpus, slug=masechet.seder)
        book, _ = Book.objects.get_or_create(
            group=group,
            slug=masechet.slug,
            defaults={"title": masechet.title, "sequence": order[masechet.slug]},
        )
        unit, _ = Unit.objects.get_or_create(
            book=book, slug=str(entry.daf), defaults={"sequence": entry.daf}
        )
        part, _ = Part.objects.get_or_create(unit=unit, slug="")
        Recording.objects.create(
            part=part, series=series, teacher=teacher, audio_url=entry.url
        )
        created += 1
    return Written(created, len(mapped) - created)


class Fetcher(Protocol):
    def get_json(self, url: str) -> object: ...


class Urllib3Fetcher:
    """A polite client: one request at a time with a pause between them."""

    def __init__(self, pause: float = 0.5) -> None:
        self._pool = urllib3.PoolManager(
            headers={"User-Agent": USER_AGENT},
            timeout=urllib3.Timeout(total=30),
            retries=urllib3.Retry(total=3, backoff_factor=2),
        )
        self._pause = pause

    def get_json(self, url: str) -> object:
        time.sleep(self._pause)
        response = self._pool.request("GET", url)
        if response.status >= 400:
            msg = f"{url}: HTTP {response.status}"
            raise OSError(msg)
        result: object = json.loads(response.data)
        return result


def default_fetcher() -> Fetcher:
    return Urllib3Fetcher()


def _ids(answer: object) -> list[str]:
    response = answer.get("response") if isinstance(answer, dict) else None
    docs = response.get("docs") if isinstance(response, dict) else None
    found: list[str] = []
    for doc in docs if isinstance(docs, list) else []:
        ident = doc.get("identifier") if isinstance(doc, dict) else None
        if isinstance(ident, str) and ident.startswith(PREFIX):
            found.append(ident)
    return sorted(found)


def _mp3(answer: object) -> str | None:
    files = answer.get("result") if isinstance(answer, dict) else None
    for entry in files if isinstance(files, list) else []:
        name = entry.get("name") if isinstance(entry, dict) else None
        if isinstance(name, str) and name.endswith(".mp3"):
            return name
    return None


def refresh(fetcher: Fetcher, known: list[Item]) -> tuple[list[Item], list[str]]:
    """Every archive item with its MP3 name; asks the archive only for the files
    of items not in `known`. Returns the items and the ids without an MP3."""
    by_id = {item.id: item for item in known}
    items: list[Item] = []
    no_mp3: list[str] = []
    for ident in _ids(fetcher.get_json(SEARCH_URL)):
        if ident in by_id:
            items.append(by_id[ident])
            continue
        name = _mp3(fetcher.get_json(f"https://archive.org/metadata/{ident}/files"))
        if name is None:
            no_mp3.append(ident)
        else:
            items.append(Item(id=ident, file=name))
    return items, no_mp3


def dump(items: list[Item]) -> str:
    lines = ",\n".join(
        "  " + json.dumps(item.model_dump(), separators=(",", ":")) for item in items
    )
    return (
        "{\n"
        ' "source":"Internet Archive, creator Rabbi Joseph Salem (permission Nov 19, 2026)",\n'
        ' "items":[\n' + lines + "\n ]\n}\n"
    )
