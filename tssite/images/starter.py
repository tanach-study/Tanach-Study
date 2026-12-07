"""The starter list of realia (spec 41, J41d): about 50 things the text names that
a picture makes clear, each with example pesukim.

The list is `data/starter_realia.json`; Jesse edits it (C-4). `coverage` says which
of its words already have a picture attached in the library.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from tssite.images.models import ImageUse

DATA_FILE = Path(__file__).parent / "data" / "starter_realia.json"


class StarterWord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    word: str
    english: str
    example_verses: list[str]
    sensitive: bool = False


class _StarterFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    words: list[StarterWord]


def starter_words(path: Path = DATA_FILE) -> list[StarterWord]:
    return _StarterFile.model_validate(json.loads(path.read_text("utf-8"))).words


def consonants(text: str) -> str:
    """The Hebrew letters of `text`, without nikud, teamim or punctuation."""
    stripped = "".join(
        ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch)
    )
    return re.sub(r"[^\u05d0-\u05ea ]", "", stripped.replace("\u05be", " ")).strip()


PREFIXES = "הבלוכמש"


def skeleton(text: str) -> list[str]:
    """The words of `text` without nikud and without vav and yod, so the full
    spelling of the list ("גורן") matches the text's own ("גֹּרֶן")."""
    return [
        w
        for w in (x.replace("ו", "").replace("י", "") for x in consonants(text).split())
        if w
    ]


def names_word(tokens: list[str], word: str) -> bool:
    """Whether the words of a use name `word`, allowing one prefix letter (הגת, בגת)."""
    wanted = skeleton(word)
    size = len(wanted)
    for start in range(len(tokens) - size + 1):
        chunk = tokens[start : start + size]
        first = chunk[0]
        if chunk[1:] == wanted[1:] and (
            first == wanted[0] or (first[:1] in PREFIXES and first[1:] == wanted[0])
        ):
            return True
    return False


@dataclass(frozen=True)
class WordCoverage:
    word: StarterWord
    pictures: int


def coverage(words: list[StarterWord] | None = None) -> list[WordCoverage]:
    """For each starter word, how many pictures (any status) name it in a use."""
    wanted = words if words is not None else starter_words()
    found: dict[str, set[int]] = {w.word: set() for w in wanted}
    for image_id, text in ImageUse.objects.exclude(word="").values_list(
        "image_id", "word"
    ):
        tokens = skeleton(text)
        for starter in wanted:
            if names_word(tokens, starter.word):
                found[starter.word].add(image_id)
    return [WordCoverage(w, len(found[w.word])) for w in wanted]
