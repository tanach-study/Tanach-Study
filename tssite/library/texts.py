"""The Hebrew and English texts (from Sefaria), read from tssite/library/data/.

The Gatsby site downloaded these files in the browser from the CDN; here they
are rendered into the page by the server. The files are identical to the ones
on the CDN.
"""

from .books import BY_KEY
from .gematriya import gematriya
from .schemas import BookText, TeamimBook, book_texts, section_starts, teamim_texts

VerseRow = dict[str, str | int]


def load_text_file(group: str, name: str) -> dict[str, BookText]:
    """Load tssite/library/data/<group>/<name>.json (kept in memory, a few at a time)."""
    return book_texts(group, name)


def load_teamim_file(name: str) -> dict[str, TeamimBook]:
    """The text with טעמים of a file's books (torah, neviim_rishonim...)."""
    return teamim_texts(name)


def teamim_chapter(
    sefer: str, perek: str | int | None
) -> tuple[list[str], list[str]] | None:
    """(verses with טעמים, paragraph marks) of one perek, or None if there is none."""
    book = BY_KEY.get(sefer)
    index = chapter_index(perek)
    if book is None or index is None:
        return None
    found = teamim_texts(book.file).get(sefer)
    if found is None or index >= len(found.hebrew):
        return None
    return found.hebrew[index], list(found.marks[index])


def section_titles(sefer: str, perek: str | int) -> dict[int, tuple[str, str]]:
    """The titled sections of a perek by the verse each begins at: (English, Hebrew)."""
    return {s.verse: (s.en, s.he) for s in section_starts().get(f"{sefer}/{perek}", [])}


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


def hebrew_verses(sefer: str, chapter: int) -> list[str]:
    """The Hebrew verses (with nikud and teamim) of chapter `chapter` of a book of
    Tanach, or [] when the book or chapter is not there."""
    book = BY_KEY.get(sefer)
    if book is None:
        return []
    return chapter_lines(load_text_file("tanach", book.file).get(book.key), chapter - 1)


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
