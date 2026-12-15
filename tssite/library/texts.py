"""The Hebrew and English texts, read from tssite/library/data/.

The Tanakh files are copies of Sefaria's export (`data/tanach/sources.json` says
which versions, from where and under what licence); the Mishna files came from
Sefaria earlier. They used to be downloaded in the browser from the CDN; here
the server renders them into the page.
"""

from .gematriya import gematriya
from .schemas import BookText, book_texts

VerseRow = dict[str, str | int]


def load_text_file(group: str, name: str) -> dict[str, BookText]:
    """Load tssite/library/data/<group>/<name>.json (kept in memory, a few at a time)."""
    return book_texts(group, name)


def chapter_index(perek: str | int | None) -> int | None:
    """The zero-based chapter index for a perek number, or None if it has none."""
    if perek is None:
        return None
    try:
        index = int(perek) - 1
    except ValueError:
        return None
    return index if index >= 0 else None


def chapter_lines(book_text: BookText | None, index: int | None) -> list[str]:
    """The Hebrew verses (or mishnayot) of one chapter."""
    if index is None or book_text is None:
        return []
    chapters = book_text.hebrew
    return chapters[index] if index < len(chapters) else []


def english_chapter_lines(book_text: BookText | None, index: int | None) -> list[str]:
    """The English verses (or mishnayot) of one chapter."""
    if index is None or book_text is None:
        return []
    chapters = book_text.english
    return chapters[index] if index < len(chapters) else []


def verse_rows(
    hebrew: list[str], english: list[str]
) -> tuple[list[VerseRow], list[VerseRow], list[VerseRow]]:
    """Build what the three text layouts show for one chapter's verses.

    Returns (hebrew_verses, english_verses, parallel_verses). The parallel
    layout stops at the shorter of the two languages, as the Gatsby site did.
    """
    hebrew_verses: list[VerseRow] = [
        {"number": gematriya(i + 1), "text": text} for i, text in enumerate(hebrew)
    ]
    english_verses: list[VerseRow] = [
        {"number": i + 1, "text": text} for i, text in enumerate(english)
    ]
    parallel_verses: list[VerseRow] = [
        {
            "number": i + 1,
            "hebrew_number": gematriya(i + 1),
            "english": english[i],
            "hebrew": hebrew[i],
        }
        for i in range(min(len(hebrew), len(english)))
    ]
    return hebrew_verses, english_verses, parallel_verses
