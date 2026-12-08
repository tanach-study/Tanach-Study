"""The public surface of `tssite.library`: the structure of what is studied, and its text."""

from tssite.library import dicta, linear, mam, parallels, texts
from tssite.library import topics as topics_file
from tssite.library.books import BOOKS, BY_KEY, BookInfo
from tssite.library.family import FamilyChart, family_chart, validate_chart
from tssite.library.gematriya import gematriya
from tssite.library.hebrew import SEFER_NAMES, perek_name
from tssite.library.models import (
    Book,
    BookGroup,
    Corpus,
    Part,
    Series,
    Sponsor,
    Unit,
)
from tssite.library.refs import (
    Reference,
    books_named,
    chapter_count,
    parse_reference,
    verse_count,
)
from tssite.library.schemas import DATA_DIR, BookText, TeamimBook
from tssite.library.search import (
    MAX_HITS,
    PhraseResult,
    VerseHit,
    hint_for,
    phrase_search,
    words_of,
)
from tssite.library.sefaria import SEFARIA_BOOKS, sefaria_book, sefaria_url
from tssite.library.sheimot import print_safe, print_safe_english
from tssite.library.texts import hebrew_verses
from tssite.library.tikkun import cut_at_marks, scroll_letters, scroll_segments
from tssite.library.topics import Topic, topics_for


def hebrew_book_name(slug: str) -> str:
    """A book of Tanach's name in Hebrew (Torah and Nach), or "" for any other."""
    book = BY_KEY.get(slug)
    return book.hebrew if book else ""


__all__ = [
    "BOOKS",
    "DATA_DIR",
    "MAX_HITS",
    "SEFARIA_BOOKS",
    "SEFER_NAMES",
    "Book",
    "BookGroup",
    "BookInfo",
    "BookText",
    "Corpus",
    "FamilyChart",
    "Part",
    "PhraseResult",
    "Reference",
    "Series",
    "Sponsor",
    "TeamimBook",
    "Topic",
    "Unit",
    "VerseHit",
    "books_named",
    "chapter_count",
    "cut_at_marks",
    "dicta",
    "family_chart",
    "gematriya",
    "hebrew_book_name",
    "hebrew_verses",
    "hint_for",
    "linear",
    "mam",
    "parallels",
    "parse_reference",
    "perek_name",
    "phrase_search",
    "print_safe",
    "print_safe_english",
    "scroll_letters",
    "scroll_segments",
    "sefaria_book",
    "sefaria_url",
    "texts",
    "topics_file",
    "topics_for",
    "validate_chart",
    "verse_count",
    "words_of",
]
