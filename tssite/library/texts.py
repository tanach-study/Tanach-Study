"""The Hebrew and English texts (from Sefaria), read from tssite/library/data/.

The Gatsby site downloaded these files in the browser from the CDN; here they
are rendered into the page by the server. The files are identical to the ones
on the CDN.
"""

import re

from .gematriya import gematriya
from .schemas import BookText, book_texts

JPS_NAME = "JPS 1917"
JPS_CREDIT = (
    "English: The Holy Scriptures (Jewish Publication Society, 1917), "
    "in the public domain, as published by Sefaria."
)

_BR = re.compile(r"\s*<br\s*/?>\s*", re.IGNORECASE)
_SMALL = re.compile(r"</?small>", re.IGNORECASE)
_OPENING_QUOTE = re.compile(r"(?:(?<=^)|(?<=[\s(\u2014\[]))\u2019(?=\w)")
_LOST_SPACE_AFTER_PLURAL = re.compile(r"(?<=s)\u2019(?=[a-z]{2,})")
_LOST_SPACE_BEFORE_SENTENCE = re.compile(r"(?<=[a-z])\u2019(?=[A-Z][a-z])")
_WHITESPACE = re.compile(r"\s+")


def clean_jps(text: str) -> str:
    """Repair what the Sefaria export did to a JPS 1917 verse, without changing a word.

    - the bracketed alternative ending that follows a verse (`<br><small>[...]</small>`
      in the export) becomes plain text, so no markup shows on the page;
    - tabs and runs of spaces collapse to one space;
    - an opening single quote that was exported as a closing one (`'Come`) becomes
      an opening quote again;
    - the space lost after a closing quote or a plural possessive (`fathers'houses`)
      is put back.
    """
    text = _SMALL.sub("", _BR.sub(" ", text))
    text = _WHITESPACE.sub(" ", text).strip()
    text = _OPENING_QUOTE.sub("\u2018", text)
    text = _LOST_SPACE_AFTER_PLURAL.sub("\u2019 ", text)
    return _LOST_SPACE_BEFORE_SENTENCE.sub("\u2019 ", text)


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


def english_credit(sefer: str, perek: str | int | None) -> str:
    """Which translation the English of a Tanach perek is, for the line under the text.

    Eichah 1 in the Sefaria export is a different translation, not JPS 1917.
    """
    if sefer == "eichah" and str(perek) == "1":
        return "English: a translation supplied by Sefaria (not JPS 1917)."
    return "English: The Holy Scriptures (Jewish Publication Society, 1917), public domain."


def jps_chapter_lines(book_text: BookText | None, index: int | None) -> list[str]:
    """The JPS 1917 verses of one chapter of the Tanach, cleaned for display."""
    return [clean_jps(line) for line in english_chapter_lines(book_text, index)]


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
