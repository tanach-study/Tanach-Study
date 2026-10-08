"""The Hebrew and English texts (from Sefaria), read from web/data/.

The Gatsby site downloaded these files in the browser from the CDN; here they
are rendered into the page by the server. The files are identical to the ones
on the CDN.
"""

import json
from functools import lru_cache
from pathlib import Path

from .gematriya import gematriya

DATA_DIR = Path(__file__).resolve().parent / "data"


@lru_cache(maxsize=4)
def load_text_file(group, name):
    """Load web/data/<group>/<name>.json (kept in memory, a few at a time)."""
    path = DATA_DIR / group / f"{name}.json"
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def chapter_index(perek):
    """The zero-based chapter index for a perek number, or None if it has none."""
    try:
        index = int(perek) - 1
    except (TypeError, ValueError):
        return None
    return index if index >= 0 else None


def chapter_lines(book_text, index):
    """The verses (or mishnayot) of one chapter, as lists of strings."""
    if index is None:
        return []
    book_text = book_text or {}
    chapters = book_text.get("hebrew") or []
    return chapters[index] if index < len(chapters) else []


def verse_rows(hebrew, english):
    """Build what the three text layouts show for one chapter's verses.

    Returns (hebrew_verses, english_verses, parallel_verses). The parallel
    layout stops at the shorter of the two languages, as the Gatsby site did.
    """
    hebrew_verses = [
        {"number": gematriya(i + 1), "text": text} for i, text in enumerate(hebrew)
    ]
    english_verses = [{"number": i + 1, "text": text} for i, text in enumerate(english)]
    parallel_verses = [
        {
            "number": i + 1,
            "hebrew_number": gematriya(i + 1),
            "english": english[i],
            "hebrew": hebrew[i],
        }
        for i in range(min(len(hebrew), len(english)))
    ]
    return hebrew_verses, english_verses, parallel_verses
