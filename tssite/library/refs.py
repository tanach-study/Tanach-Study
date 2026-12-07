"""Find a book, perek and verse in what someone typed: "Ruth 2", "רות ב",
"rut 2", "Shmuel Bet 3", "I Samuel 3:4", "שמואל א׳ ג׳"."""

import re
import unicodedata
from dataclasses import dataclass

from tssite.library import texts
from tssite.library.books import BOOKS, BY_KEY, BookInfo

_MARKS = re.compile(r"[\u0591-\u05c7\u05f3\u05f4'\"’‘“”`´\u200d\u200f\u200e]")
_FINAL = str.maketrans("ךםןףץ", "כמנפצ")
_VALUES = {
    **dict(zip("אבגדהוזחט", range(1, 10), strict=True)),
    **dict(zip("יכלמנסעפצ", range(10, 100, 10), strict=True)),
    **dict(zip("קרשת", (100, 200, 300, 400), strict=True)),
}
_ROMAN = re.compile(r"^(iii|ii|i)\s+", re.I)
_ORDINAL = re.compile(r"^(1st|first)\s+|^(2nd|second)\s+", re.I)
_HEBREW = re.compile(r"[\u05d0-\u05ea]")

# Names two books share ("Samuel 3" could be either), by what a person types
_FAMILIES = {
    "samuel": ("shemuel1", "shemuel2"),
    "shmuel": ("shemuel1", "shemuel2"),
    "shemuel": ("shemuel1", "shemuel2"),
    "שמואל": ("shemuel1", "shemuel2"),
    "kings": ("melachim1", "melachim2"),
    "melachim": ("melachim1", "melachim2"),
    "melakhim": ("melachim1", "melachim2"),
    "מלכים": ("melachim1", "melachim2"),
    "chronicles": ("divre-hayamim-1", "divre-hayamim-2"),
    "divrei hayamim": ("divre-hayamim-1", "divre-hayamim-2"),
    "divre hayamim": ("divre-hayamim-1", "divre-hayamim-2"),
    "dibre hayamim": ("divre-hayamim-1", "divre-hayamim-2"),
    "דברי הימים": ("divre-hayamim-1", "divre-hayamim-2"),
}
_PART_WORDS = {"aleph": 1, "alef": 1, "bet": 2, "beit": 2, "beis": 2, "א": 1, "ב": 2}


def key_of(text: str) -> str:
    """A name to compare on: no spaces, points, geresh or gershayim, no final
    letters; Latin letters lower-cased, doubled letters and a trailing h dropped
    (Ruth is rut), kh read as ch."""
    text = unicodedata.normalize("NFKC", text)
    text = _MARKS.sub("", text).translate(_FINAL).lower().replace("kh", "ch")
    text = re.sub(r"[^a-z\u05d0-\u05ea0-9]", "", text)
    text = re.sub(r"([a-z])\1+", r"\1", text)
    return text[:-1] if text.endswith("h") and len(text) > 2 else text


def _spellings() -> dict[str, tuple[str, ...]]:
    table: dict[str, list[str]] = {}

    def add(spelling: str, key: str) -> None:
        keys = table.setdefault(key_of(spelling), [])
        if key not in keys:
            keys.append(key)

    for book in BOOKS:
        for spelling in (*book.aliases, book.hebrew):
            add(spelling, book.key)
    for family, keys in _FAMILIES.items():
        for key in keys:
            add(family, key)
    return {spelling: tuple(keys) for spelling, keys in table.items()}


_TABLE = _spellings()


def hebrew_numeral(text: str) -> int | None:
    """What a Hebrew numeral says (ב is 2, י״ח is 18), or None."""
    cleaned = _MARKS.sub("", text).translate(_FINAL)
    if not cleaned or not all(_HEBREW.fullmatch(letter) for letter in cleaned):
        return None
    total = sum(_VALUES.get(letter, 0) for letter in cleaned)
    return total if 0 < total <= 150 else None


def _number(token: str) -> int | None:
    token = token.strip()
    if token.isdigit() and len(token) <= 3:
        return int(token)
    return hebrew_numeral(token)


def _normalised_name(text: str) -> str:
    text = text.strip()
    text = _ROMAN.sub(lambda m: f"{len(m.group(1))} ", text)
    return _ORDINAL.sub(lambda m: "1 " if m.group(1) else "2 ", text)


def books_named(text: str) -> list[BookInfo]:
    """The books a name could be: usually one, two for "Samuel" and the like,
    none if it is not a book of Tanach."""
    key = key_of(_normalised_name(text))
    if not key:
        return []
    if key in _TABLE:
        return [BY_KEY[k] for k in _TABLE[key]]
    # An abbreviation people cut a name down to ("deut", "levit")
    if len(key) >= 4:
        found = {
            k
            for spelling, keys in _TABLE.items()
            if spelling.startswith(key)
            for k in keys
        }
        books = [book for book in BOOKS if book.key in found]
        if len(books) == 1 or (
            len({book.family for book in books}) == 1 and books[0].family
        ):
            return books
    return []


@dataclass(frozen=True)
class Reference:
    book: BookInfo
    chapter: int | None = None
    verse: int | None = None

    def label(self) -> str:
        where = f" {self.chapter}" if self.chapter else ""
        return f"{self.book.english}{where}" + (f":{self.verse}" if self.verse else "")


def chapter_count(book: BookInfo) -> int:
    return len(texts.load_text_file("tanach", book.file)[book.key].hebrew)


def verse_count(book: BookInfo, chapter: int) -> int:
    chapters = texts.load_text_file("tanach", book.file)[book.key].hebrew
    return len(chapters[chapter - 1]) if 1 <= chapter <= len(chapters) else 0


def parse_reference(query: str) -> list[Reference]:
    """What the query points at: one reference, or both books of a pair when
    it does not say which ("Samuel 3"), or [] if it is not a reference.

    A chapter or verse that the book does not have gives []."""
    tokens = query.replace(":", " : ").replace("׃", " : ").split()
    if not tokens:
        return []
    verse: int | None = None
    chapter: int | None = None
    rest = tokens
    if len(tokens) >= 4 and tokens[-2] == ":":
        verse, chapter = _number(tokens[-1]), _number(tokens[-3])
        rest = tokens[:-3]
        if verse is None or chapter is None:
            return []
        return _checked(books_named(" ".join(rest)), chapter, verse)
    # Whole query as a book first ("Kings 2" is II Kings), then name + chapter
    whole = books_named(" ".join(tokens))
    with_chapter: list[Reference] = []
    if len(tokens) >= 2:
        chapter = _number(tokens[-1])
        if chapter is not None:
            with_chapter = _checked(books_named(" ".join(tokens[:-1])), chapter, None)
    if len(whole) == 1 or (whole and not with_chapter):
        return [Reference(book) for book in whole]
    return with_chapter


def _checked(books: list[BookInfo], chapter: int, verse: int | None) -> list[Reference]:
    found = []
    for book in books:
        if not 1 <= chapter <= chapter_count(book):
            continue
        if verse is not None and not 1 <= verse <= verse_count(book, chapter):
            continue
        found.append(Reference(book, chapter, verse))
    return found
