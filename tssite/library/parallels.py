"""'Other places in Tanach' for a perek, and where Chazal quote its פסוקים
(spec 66; J25b, J38f).

The page never calls anyone. Everything comes from a committed file per book,
`tssite/library/data/parallels/<sefer>.json`, which the staff command
`generate_parallels` writes offline:

- **phrase** parallels: runs of three or more words that appear in this pasuk
  and in only a few other places in Tanach (from our own text, no outside call);
- **sefaria** parallels: Sefaria's Tanakh-to-Tanakh links (quotations and
  allusions), fetched only when the command is run with `--fetch-sefaria` and
  PARALLELS_FETCH_ENABLED is on;
- **curated** parallels: entered by a person (`"source": "curated"`);
- **chazal**: per pasuk, how often Chazal quote it and the top sources, from
  Dicta's parallels service, only with permission (D-24) and a DICTA_API_URL.

Shared words are highlighted in both verses when the page is drawn.
"""

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe
from pydantic import BaseModel, Field

from tssite.library.books import BOOKS, BookInfo
from tssite.library.search import _TAGS, _highlight, _index, words_of

DATA_DIR = Path(__file__).resolve().parent / "data" / "parallels"
MIN_WORDS = 3
MAX_WORDS = 6
# A run of words found in more places than this is a formula, not a parallel
MAX_PLACES = 4
# Words too common to make a run count on their own
COMMON = frozenset(
    [
        "את",
        "אשר",
        "על",
        "אל",
        "כי",
        "לא",
        "ויאמר",
        "יהוה",
        "אלהים",
        "ואת",
        "כל",
        "בני",
        "בן",
        "עד",
        "גם",
        "הוא",
        "היא",
        "הם",
        "אם",
        "מן",
        "לו",
        "לה",
        "להם",
        "בו",
        "בה",
        "ויהי",
        "והנה",
        "אני",
        "אנכי",
        "אתה",
        "זה",
        "זאת",
        "לך",
        "לי",
        "לכם",
        "עם",
        "ישראל",
        "ביום",
        "היום",
        "ההוא",
        "ההיא",
        "ויען",
        "ויקרא",
        "וידבר",
        "לאמר",
        "אמר",
        "כה",
    ]
)


class Place(BaseModel):
    sefer: str
    chapter: int
    verse: int
    shared: list[str] = Field(default_factory=list)
    source: str = "phrase"  # phrase | sefaria | curated
    note: str = ""


class ChazalSource(BaseModel):
    ref: str
    url: str = ""


class ChazalCount(BaseModel):
    count: int = 0
    top: list[ChazalSource] = Field(default_factory=list)


class ChapterParallels(BaseModel):
    # verse number (as a string, JSON keys) -> places
    verses: dict[str, list[Place]] = Field(default_factory=dict)
    chazal: dict[str, ChazalCount] = Field(default_factory=dict)


class BookParallels(BaseModel):
    sefer: str
    note: str = ""
    chapters: dict[str, ChapterParallels] = Field(default_factory=dict)


_BY_KEY: dict[str, BookInfo] = {book.key: book for book in BOOKS}


def book_info(sefer: str) -> BookInfo | None:
    return _BY_KEY.get(sefer)


@lru_cache(maxsize=64)
def _load(sefer: str, directory: str) -> BookParallels | None:
    path = Path(directory) / f"{sefer}.json"
    if not path.is_file():
        return None
    return BookParallels.model_validate_json(path.read_text(encoding="utf-8"))


def load_book(sefer: str, directory: Path = DATA_DIR) -> BookParallels | None:
    return _load(sefer, str(directory))


@dataclass(frozen=True)
class ParallelView:
    verse: int
    here_html: SafeString
    there_label: str
    there_hebrew: str
    there_sefer: str
    there_chapter: int
    there_verse: int
    there_html: SafeString
    source: str
    note: str


@dataclass(frozen=True)
class ChazalView:
    verse: int
    count: int
    top: tuple[ChazalSource, ...]


@dataclass(frozen=True)
class PerekParallels:
    places: tuple[ParallelView, ...] = ()
    chazal: tuple[ChazalView, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.places or self.chazal)


@lru_cache(maxsize=1)
def _by_ref() -> dict[tuple[str, int, int], str]:
    return {(p.book.key, p.chapter, p.verse): p.raw for p in _index()}


def _raw(sefer: str, chapter: int, verse: int) -> str:
    return _by_ref().get((sefer, chapter, verse), "")


def _marked(raw: str, shared: Sequence[str]) -> SafeString:
    words = [w for phrase in shared for w in [words_of(phrase)] if w]
    if not words:
        return mark_safe(escape(_TAGS.sub("", raw)))
    # Mark the longest shared run (the file keeps the longest first)
    return _highlight(raw, words[0])


def parallels_for(sefer: str, perek: str, directory: Path = DATA_DIR) -> PerekParallels:
    """The perek's parallels and Chazal counts from its book's file, or nothing."""
    book = load_book(sefer, directory)
    if book is None or not perek.isdecimal():
        return PerekParallels()
    chapter = book.chapters.get(str(int(perek)))
    if chapter is None:
        return PerekParallels()
    places: list[ParallelView] = []
    order = {"curated": 0, "sefaria": 1, "phrase": 2}
    for key in sorted(chapter.verses, key=int):
        verse = int(key)
        here = _raw(sefer, int(perek), verse)
        for place in sorted(chapter.verses[key], key=lambda p: order.get(p.source, 9)):
            there = book_info(place.sefer)
            if there is None:
                continue
            places.append(
                ParallelView(
                    verse=verse,
                    here_html=_marked(here, place.shared),
                    there_label=f"{there.english} {place.chapter}:{place.verse}",
                    there_hebrew=there.hebrew,
                    there_sefer=place.sefer,
                    there_chapter=place.chapter,
                    there_verse=place.verse,
                    there_html=_marked(
                        _raw(place.sefer, place.chapter, place.verse), place.shared
                    ),
                    source=place.source,
                    note=place.note,
                )
            )
    chazal = tuple(
        ChazalView(int(key), value.count, tuple(value.top))
        for key, value in sorted(chapter.chazal.items(), key=lambda kv: int(kv[0]))
        if value.count
    )
    return PerekParallels(tuple(places), chazal)


# --- Offline generation (the staff command) -------------------------------------


def _runs(words: list[str]) -> Iterable[tuple[int, int]]:
    """(start, length) of every run worth testing, longest first."""
    for size in range(min(MAX_WORDS, len(words)), MIN_WORDS - 1, -1):
        for start in range(len(words) - size + 1):
            run = words[start : start + size]
            if sum(1 for w in run if w not in COMMON) >= 2 and len("".join(run)) >= 9:
                yield start, size


def phrase_parallels(sefer: str, chapter: int) -> dict[int, list[Place]]:
    """For each pasuk of the chapter, the other places (outside this chapter)
    that share a rare run of words with it. Our own text only."""
    index = _index()
    found: dict[int, list[Place]] = {}
    for pasuk in index:
        if pasuk.book.key != sefer or pasuk.chapter != chapter:
            continue
        words = pasuk.joined.split()
        covered: dict[tuple[str, int, int], set[int]] = {}
        for start, size in _runs(words):
            positions = set(range(start, start + size))
            needle = " " + " ".join(words[start : start + size]) + " "
            hits = [
                other
                for other in index
                if needle in other.joined
                and not (other.book.key == sefer and other.chapter == chapter)
            ]
            if not hits or len(hits) > MAX_PLACES:
                continue
            for other in hits:
                key = (other.book.key, other.chapter, other.verse)
                if positions <= covered.get(key, set()):
                    continue  # a longer run already links these two
                covered.setdefault(key, set()).update(positions)
                found.setdefault(pasuk.verse, []).append(
                    Place(
                        sefer=other.book.key,
                        chapter=other.chapter,
                        verse=other.verse,
                        shared=[" ".join(words[start : start + size])],
                        source="phrase",
                    )
                )
    return found


def write_book(book: BookParallels, directory: Path = DATA_DIR) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{book.sefer}.json"
    data = book.model_dump(mode="json", exclude_defaults=False)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    _load.cache_clear()
    return path
