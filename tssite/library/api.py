"""The public surface of `tssite.library`: the structure of what is studied, and its text."""

from tssite.library import texts
from tssite.library.books import BOOKS, BookInfo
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
from tssite.library.refs import Reference, books_named, chapter_count, parse_reference
from tssite.library.schemas import BookText
from tssite.library.search import (
    MAX_HITS,
    PhraseResult,
    VerseHit,
    hint_for,
    phrase_search,
    words_of,
)
from tssite.library.sefaria import sefaria_url
from tssite.library.sheimot import print_safe, print_safe_english

__all__ = [
    "BOOKS",
    "MAX_HITS",
    "SEFER_NAMES",
    "Book",
    "BookGroup",
    "BookInfo",
    "BookText",
    "Corpus",
    "Part",
    "PhraseResult",
    "Reference",
    "Series",
    "Sponsor",
    "Unit",
    "VerseHit",
    "books_named",
    "chapter_count",
    "gematriya",
    "hint_for",
    "parse_reference",
    "perek_name",
    "phrase_search",
    "print_safe",
    "print_safe_english",
    "sefaria_url",
    "texts",
    "words_of",
]
