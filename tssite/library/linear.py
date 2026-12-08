"""Linear English (spec 39): a word-by-word gloss under each Hebrew word.

There is no free linear translation of the Tanach (decision D-14), so no data
ships. When there is one, it is one file per book, `data/linear/<book>.json`:

    {"<chapter>": {"<verse>": [[<word index>, "<gloss>"], ...]}}

The word index counts the words of the verse as stored in `data/tanach_teamim`
(split on spaces: a word joined to the next with a maqaf is one word, so its gloss
covers both). A word with no entry just has no gloss. A book with no file has no
linear English, and the page offers none.
"""

import json
import logging
from functools import lru_cache
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from tssite.library.books import BY_KEY
from tssite.library.schemas import DATA_DIR

log = logging.getLogger(__name__)

DEFAULT_DIR = DATA_DIR / "linear"


_BOOK = TypeAdapter(dict[str, dict[str, list[tuple[int, str]]]])


@lru_cache(maxsize=8)
def _load(directory: Path, sefer: str) -> dict[str, dict[str, list[tuple[int, str]]]]:
    path = directory / f"{sefer}.json"
    if sefer not in BY_KEY or not path.is_file():
        return {}
    try:
        return _BOOK.validate_json(path.read_bytes())
    except (ValidationError, json.JSONDecodeError):
        log.exception("the linear English file %s is not valid", path)
        return {}


def has_linear(sefer: str, directory: Path = DEFAULT_DIR) -> bool:
    """Whether there is linear English for this book."""
    return bool(_load(directory, sefer))


def chapter_glosses(
    sefer: str, perek: str | int, directory: Path = DEFAULT_DIR
) -> dict[int, dict[int, str]]:
    """verse number -> word index -> gloss, for one perek ({} if it has none)."""
    verses = _load(directory, sefer).get(str(perek), {})
    return {
        int(verse): dict(pairs) for verse, pairs in verses.items() if verse.isdigit()
    }


def align(line: str, glosses: dict[int, str]) -> list[tuple[str, str]]:
    """A verse's Hebrew words, each with its gloss ("" where there is none)."""
    return [(word, glosses.get(i, "")) for i, word in enumerate(line.split())]


def clear_cache() -> None:
    _load.cache_clear()
