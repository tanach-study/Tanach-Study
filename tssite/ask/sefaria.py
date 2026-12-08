"""The exact text under an answer (J38e): the pesukim the cited classes talk about.

Tanach comes from our own text files (the same Sefaria texts the perek pages
show), so no outside call is made; each one links to the perek on Sefaria for
the commentaries. A verse is shown when a cited passage names it ("6:11",
"verse 11", "פסוק יא"); otherwise the perek is only linked.
"""

import re
from dataclasses import dataclass

from django.utils.html import strip_tags

from tssite.library.api import BOOKS, gematriya, hebrew_verses, sefaria_url, texts

# How many pesukim one answer may show
MAX_VERSES = 3
_CHAPTER_VERSE = re.compile(r"\b(\d{1,3}):(\d{1,3})\b")
_VERSE_EN = re.compile(r"\bverses?\s+(\d{1,3})\b", re.IGNORECASE)
_VERSE_HE = re.compile(r"פסוק\s+([\u05d0-\u05ea]{1,3}(?:[״\"'׳][\u05d0-\u05ea]?)?)")
_BY_KEY = {book.key: book for book in BOOKS}
_GERESH = str.maketrans("", "", "״\"'׳")


@dataclass(frozen=True)
class PasukText:
    sefer: str
    chapter: int
    verse: int
    label: str
    label_he: str
    hebrew: str
    english: str
    sefaria: str

    @property
    def ref(self) -> str:
        return self.label


def _hebrew_number(letters: str) -> int | None:
    letters = letters.translate(_GERESH)
    for n in range(1, 200):
        if gematriya(n).translate(_GERESH) == letters:
            return n
    return None


def verses_named(text: str, chapter: int) -> list[tuple[int, int]]:
    """(chapter, verse) pairs a passage names, in order, without repeats."""
    found: list[tuple[int, int]] = []
    for match in _CHAPTER_VERSE.finditer(text):
        found.append((int(match.group(1)), int(match.group(2))))
    for match in _VERSE_EN.finditer(text):
        found.append((chapter, int(match.group(1))))
    for match in _VERSE_HE.finditer(text):
        number = _hebrew_number(match.group(1))
        if number:
            found.append((chapter, number))
    return list(dict.fromkeys(found))


def pasuk(sefer: str, chapter: int, verse: int) -> PasukText | None:
    """One pasuk, or None if the book, chapter or verse is not in our texts."""
    book = _BY_KEY.get(sefer)
    if book is None or verse < 1:
        return None
    hebrew = hebrew_verses(sefer, chapter)
    if verse > len(hebrew):
        return None
    english = texts.english_chapter_lines(
        texts.load_text_file("tanach", book.file).get(book.key), chapter - 1
    )
    return PasukText(
        sefer=sefer,
        chapter=chapter,
        verse=verse,
        label=f"{book.english} {chapter}:{verse}",
        label_he=f"{book.hebrew} {gematriya(chapter)}:{gematriya(verse)}",
        hebrew=hebrew[verse - 1],
        english=strip_tags(english[verse - 1]) if verse <= len(english) else "",
        sefaria=sefaria_url(sefer, str(chapter)) or "",
    )


def texts_for(passages: list[tuple[str, int, str]]) -> list[PasukText]:
    """The pesukim named in cited passages, given (sefer, chapter, passage text)."""
    out: list[PasukText] = []
    for sefer, chapter, text in passages:
        for ch, verse in verses_named(text, chapter):
            found = pasuk(sefer, ch, verse)
            if found is not None and found not in out:
                out.append(found)
            if len(out) >= MAX_VERSES:
                return out
    return out
