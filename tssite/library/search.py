"""Find an exact Hebrew phrase in the text of Tanach.

The text of all 39 books (about 23,000 pesukim) is turned into consonants once
per process, the first time someone searches; a query is then a substring test
on each pasuk, a few milliseconds in all. Pointing, trope and the small
signs of the text (ketiv/qere brackets, paseq, sof pasuk) do not matter to a
match; maqaf is a word break; final letters are kept as written.
"""

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from tssite.library import texts
from tssite.library.books import BOOKS, BookInfo

MIN_WORDS = 2
MIN_LETTERS = 4
MAX_HITS = 300

# Points and trope; the maqaf, paseq and sof pasuk are word breaks, not marks
_MARKS = re.compile(
    r"[\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4-\u05c7\u200d\u200c\u200e\u200f]"
)
_BREAKS = re.compile(r"[\u05be\u05c0\u05c3]")
_TAGS = re.compile(r"<[^>]*>")
_NOT_LETTER = re.compile(r"[^\u05d0-\u05ea]")
_TOKEN = re.compile(r"[^\s\u05be]+")
_SCOPES = ("tanach", "torah", "neviim", "ketuvim")


def words_of(text: str) -> list[str]:
    """The consonant words of a Hebrew text, in order."""
    text = unicodedata.normalize("NFC", _TAGS.sub(" ", text))
    text = _BREAKS.sub(" ", _MARKS.sub("", unicodedata.normalize("NFD", text)))
    return [w for w in (_NOT_LETTER.sub("", w) for w in text.split()) if w]


def hint_for(phrase: str) -> str | None:
    """Why a phrase is too short to search for, or None if it is fine."""
    words = words_of(phrase)
    if not words:
        return "Type a Hebrew phrase to find it in Tanach."
    if len(words) < MIN_WORDS and len("".join(words)) < MIN_LETTERS:
        return (
            "That is too common to search for on its own. "
            "Try two words, or a word of four letters or more."
        )
    return None


@dataclass(frozen=True)
class _Pasuk:
    book: BookInfo
    chapter: int
    verse: int
    raw: str
    joined: str


@dataclass(frozen=True)
class VerseHit:
    book: BookInfo
    chapter: int
    verse: int
    html: SafeString
    """The pasuk as written, with the matched words in <mark>."""

    def label(self) -> str:
        return f"{self.book.english} {self.chapter}:{self.verse}"


@dataclass(frozen=True)
class PhraseResult:
    hits: list[VerseHit]
    total: int
    """How many places the phrase is (hits holds the first MAX_HITS)."""


@lru_cache(maxsize=1)
def _index() -> tuple[_Pasuk, ...]:
    rows: list[_Pasuk] = []
    for book in BOOKS:
        text = texts.load_text_file("tanach", book.file)[book.key]
        for chapter, verses in enumerate(text.hebrew, start=1):
            for verse, raw in enumerate(verses, start=1):
                joined = " " + " ".join(words_of(raw)) + " "
                rows.append(_Pasuk(book, chapter, verse, raw, joined))
    return tuple(rows)


def _highlight(raw: str, phrase: list[str]) -> SafeString:
    """The pasuk with each run of words that spells the phrase marked."""
    clean = _TAGS.sub("", raw)
    spans: list[tuple[int, int]] = []
    tokens: list[str] = []
    for match in _TOKEN.finditer(clean):
        word = "".join(words_of(match.group()))
        if word:
            tokens.append(word)
            spans.append(match.span())
    # A token with a maqaf-less slash or two words in one is a rarity; when the
    # token count and the word count disagree, mark nothing rather than guess.
    size = len(phrase)
    starts = [
        i for i in range(len(tokens) - size + 1) if tokens[i : i + size] == phrase
    ]
    out: list[str] = []
    cursor = 0
    for start in starts:
        first, last = spans[start][0], spans[start + size - 1][1]
        if first < cursor:
            continue
        out.append(escape(clean[cursor:first]))
        out.append(f"<mark>{escape(clean[first:last])}</mark>")
        cursor = last
    out.append(escape(clean[cursor:]))
    return mark_safe("".join(out))


def phrase_search(
    phrase: str, scope: str = "tanach", book: BookInfo | None = None
) -> PhraseResult:
    """Every pasuk that holds the phrase (whole words, in this order), in the
    order of Tanach, optionally only in the Torah, Neviim, Ketuvim or one book."""
    words = words_of(phrase)
    if not words or scope not in _SCOPES:
        return PhraseResult([], 0)
    needle = " " + " ".join(words) + " "
    hits: list[VerseHit] = []
    total = 0
    for pasuk in _index():
        if needle not in pasuk.joined:
            continue
        if book is not None and pasuk.book.key != book.key:
            continue
        if scope != "tanach" and pasuk.book.scope != scope:
            continue
        total += 1
        if len(hits) < MAX_HITS:
            hits.append(
                VerseHit(
                    pasuk.book,
                    pasuk.chapter,
                    pasuk.verse,
                    _highlight(pasuk.raw, words),
                )
            )
    return PhraseResult(hits, total)
