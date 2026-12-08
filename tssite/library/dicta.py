"""Outside text services the staff commands may use (spec 66). The site's pages
never call any of them.

Each sits behind a small interface with a fake for tests:

- `LinkSource`: Sefaria's Tanakh-to-Tanakh links for a chapter
  (`SefariaLinks`, like `generate_topics`, run by staff where Sefaria can be
  reached, only with PARALLELS_FETCH_ENABLED on).
- `ChazalSource`: how often Chazal quote each pasuk, and where (Dicta's
  parallels service). `DictaChazal` runs only with DICTA_PARALLELS_URL set,
  after Dicta agree to the use (decision D-24); Dicta is a non-profit, so
  batches are small and slow.
- `Nakdan`: add ניקוד to Hebrew we write ourselves (summaries, insights) with
  Dicta's Nakdan. `DictaNakdan` runs only with DICTA_NAKDAN_URL set (D-24).

The request and answer shapes of the two Dicta services are to be confirmed with
Dicta when D-24 is settled; the parsers below are deliberately lenient and the
tests pin only the fakes.
"""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from tssite.library.parallels import ChazalCount, ChazalSource, Place
from tssite.library.sefaria import SEFARIA_BOOKS

USER_AGENT = "TanachStudy parallels builder (info@tanachstudy.com)"
_SEFARIA_KEYS = {name: key for key, name in SEFARIA_BOOKS.items()}
_SEFARIA_KEYS.update(
    {
        "Genesis": "bereshit",
        "Exodus": "shemot",
        "Leviticus": "vayikra",
        "Numbers": "bemidbar",
        "Deuteronomy": "devarim",
    }
)
KEEP_TYPES = ("quotation", "allusion", "related", "reference")


class ServiceError(Exception):
    pass


type Json = None | bool | int | float | str | list["Json"] | dict[str, "Json"]


def _request(url: str, body: Mapping[str, Json] | None = None) -> Json:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            **({"Content-Type": "application/json"} if data else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            parsed: Json = json.loads(response.read().decode("utf-8"))
            return parsed
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        message = f"{url} did not answer: {error}"
        raise ServiceError(message) from error


def parse_ref(ref: str) -> tuple[str, int, int] | None:
    """("shemot", 3, 12) from Sefaria's "Exodus 3:12" (the first verse of a range)."""
    name, _, place = ref.rpartition(" ")
    key = _SEFARIA_KEYS.get(name)
    chapter, _, verse = place.partition(":")
    verse = verse.split("-")[0]
    if key is None or not chapter.isdecimal() or not verse.isdecimal():
        return None
    return key, int(chapter), int(verse)


class LinkSource(Protocol):
    def chapter_links(self, sefer: str, chapter: int) -> dict[int, list[Place]]: ...


class SefariaLinks:
    """Sefaria's links API: the Tanakh links of every pasuk of a chapter."""

    def __init__(self, base: str = "https://www.sefaria.org/api/links/") -> None:
        self.base = base

    def chapter_links(self, sefer: str, chapter: int) -> dict[int, list[Place]]:
        name = SEFARIA_BOOKS.get(sefer) or {v: k for k, v in _SEFARIA_KEYS.items()}.get(
            sefer
        )
        if name is None:
            return {}
        answer = _request(f"{self.base}{urllib.parse.quote(f'{name} {chapter}')}")
        return parse_sefaria_links(answer, sefer, chapter)


def parse_sefaria_links(
    answer: Json, sefer: str, chapter: int
) -> dict[int, list[Place]]:
    found: dict[int, list[Place]] = {}
    if not isinstance(answer, list):
        return found
    for item in answer:
        if not isinstance(item, dict) or item.get("category") != "Tanakh":
            continue
        kind = str(item.get("type") or "")
        if kind and kind not in KEEP_TYPES:
            continue
        here = parse_ref(str(item.get("anchorRef") or ""))
        there = parse_ref(str(item.get("ref") or ""))
        if here is None or there is None or here[:2] != (sefer, chapter):
            continue
        if there[:2] == (sefer, chapter):
            continue
        found.setdefault(here[2], []).append(
            Place(
                sefer=there[0],
                chapter=there[1],
                verse=there[2],
                source="sefaria",
                note=kind,
            )
        )
    return found


class ChazalQuotes(Protocol):
    def quotes(self, verses: Sequence[str]) -> dict[int, ChazalCount]: ...


@dataclass
class DictaChazal:
    """Dicta's parallels service, one pasuk at a time, slowly (D-24)."""

    url: str
    pause_seconds: float = 2.0
    top: int = 5

    def quotes(self, verses: Sequence[str]) -> dict[int, ChazalCount]:
        out: dict[int, ChazalCount] = {}
        for number, text in enumerate(verses, start=1):
            answer = _request(self.url, {"text": text})
            results = answer.get("results", []) if isinstance(answer, dict) else answer
            sources: list[ChazalSource] = []
            if isinstance(results, list):
                for item in results:
                    if not isinstance(item, dict):
                        continue
                    ref = str(item.get("ref") or item.get("compBookXmlId") or "")
                    if ref:
                        sources.append(
                            ChazalSource(ref=ref, url=str(item.get("url") or ""))
                        )
            if sources:
                out[number] = ChazalCount(count=len(sources), top=sources[: self.top])
            time.sleep(self.pause_seconds)
        return out


class Nakdan(Protocol):
    def add_niqqud(self, text: str) -> str: ...


@dataclass
class DictaNakdan:
    """Dicta's Nakdan for modern Hebrew (D-24)."""

    url: str

    def add_niqqud(self, text: str) -> str:
        answer = _request(self.url, {"task": "nakud", "genre": "modern", "data": text})
        tokens = answer.get("data") if isinstance(answer, dict) else answer
        if not isinstance(tokens, list):
            raise ServiceError("the Nakdan's answer had no words")
        out: list[str] = []
        for token in tokens:
            if not isinstance(token, dict):
                continue
            word = str(token.get("str") or "")
            nakdan = token.get("nakdan")
            options = (
                nakdan.get("options")
                if isinstance(nakdan, dict)
                else token.get("options")
            )
            if not token.get("sep") and isinstance(options, list) and options:
                first = options[0]
                if isinstance(first, dict):
                    word = str(first.get("w") or word)
                elif isinstance(first, str):
                    word = first
            out.append(word.replace("|", ""))
        return "".join(out)


# Spec 80, J27d: works indexed by pasuk ('this pasuk is discussed in …'), from
# the links Sefaria already has from a collection (Covenant and Conversation) to
# the Tanakh. Link only; staff run `import_pasuk_references`, never a page.


@dataclass(frozen=True)
class WorkLink:
    sefer: str
    chapter: int
    verse: int
    verse_end: int | None
    title: str  # Sefaria's ref of the piece, e.g. "Covenant and Conversation, Genesis, Vayeshev, ..."
    url: str


class WorkLinkSource(Protocol):
    def work_links(
        self, sefer: str, chapter: int, collection: str
    ) -> list[WorkLink]: ...


def _verse_end(ref: str) -> int | None:
    _, _, place = ref.rpartition(" ")
    end = place.partition("-")[2]
    end = end.rpartition(":")[2] if end else ""
    return int(end) if end.isdecimal() else None


def parse_work_links(
    answer: Json, sefer: str, chapter: int, collection: str
) -> list[WorkLink]:
    """The links of one collection to a chapter, from Sefaria's links API answer.
    Matched on the collection's English title (`collectiveTitle.en` or
    `index_title`)."""
    found: list[WorkLink] = []
    if not isinstance(answer, list):
        return found
    wanted = collection.casefold()
    for item in answer:
        if not isinstance(item, dict):
            continue
        titles = item.get("collectiveTitle")
        title_en = titles.get("en") if isinstance(titles, dict) else None
        names = {str(title_en or ""), str(item.get("index_title") or "")}
        if wanted not in {n.casefold() for n in names if n}:
            continue
        anchor = str(item.get("anchorRef") or "")
        here = parse_ref(anchor)
        ref = str(item.get("ref") or "")
        if here is None or here[:2] != (sefer, chapter) or not ref:
            continue
        found.append(
            WorkLink(
                sefer=sefer,
                chapter=chapter,
                verse=here[2],
                verse_end=_verse_end(anchor),
                title=ref,
                url="https://www.sefaria.org/"
                + urllib.parse.quote(ref.replace(" ", "_"), safe=",_.:"),
            )
        )
    return found


class SefariaWorkLinks:
    """Sefaria's links API for one chapter, kept to one collection."""

    def __init__(self, base: str = "https://www.sefaria.org/api/links/") -> None:
        self.base = base

    def work_links(self, sefer: str, chapter: int, collection: str) -> list[WorkLink]:
        name = SEFARIA_BOOKS.get(sefer) or {v: k for k, v in _SEFARIA_KEYS.items()}.get(
            sefer
        )
        if name is None:
            return []
        answer = _request(f"{self.base}{urllib.parse.quote(f'{name} {chapter}')}")
        return parse_work_links(answer, sefer, chapter, collection)
