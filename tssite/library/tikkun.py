"""The plain column of a תיקון (spec 37): the letters as a Torah scroll has
them. No vowels, no cantillation marks, no maqaf (the scroll separates words
with a space), no sof pasuk and no paseq. A ketiv/qere in the Torah is written
as the ketiv, as in the scroll (the text with טעמים has the qere)."""

import re

# Every Hebrew point and mark: cantillation U+0591 to U+05AF, vowels and meteg
# U+05B0 to U+05BD, maqaf U+05BE, rafe U+05BF, paseq U+05C0, shin and sin dots,
# sof pasuk U+05C3, the upper and lower dots, nun hafukha U+05C6, qamats qatan U+05C7,
# and the combining grapheme joiner U+034F that MAM puts between marks
_MARKS = re.compile("[\u0591-\u05bd\u05bf-\u05c7\u034f]")
_MAQAF = "\u05be"
_SPACES = re.compile(r"\s+")


def scroll_letters(text: str, ketiv_qere: tuple[tuple[str, str], ...] = ()) -> str:
    """The verse as written in a Torah scroll: letters and spaces only."""
    for ketiv, qere in ketiv_qere:
        if qere in text:
            text = text.replace(qere, ketiv)
    text = text.replace(_MAQAF, " ")
    return _SPACES.sub(" ", _MARKS.sub("", text)).strip()


def cut_at_marks(
    text: str, inner: tuple[tuple[int, str], ...] = ()
) -> list[tuple[str, str]]:
    """The verse cut where the text has a paragraph mark inside it:
    [(words, mark after them)], the last mark "".

    `inner` is (number of words of the text before the mark, "petucha"|"setuma").
    """
    words = text.split()
    cuts = dict(inner)
    segments: list[tuple[str, str]] = []
    start = 0
    for position in sorted(cuts):
        if start < position <= len(words):
            segments.append((" ".join(words[start:position]), cuts[position]))
            start = position
    segments.append((" ".join(words[start:]), ""))
    return segments


def scroll_segments(
    text: str,
    ketiv_qere: tuple[tuple[str, str], ...] = (),
    inner: tuple[tuple[int, str], ...] = (),
) -> list[tuple[str, str]]:
    """The verse as a scroll writes it, cut at its inner paragraph marks."""
    for ketiv, qere in ketiv_qere:
        text = text.replace(qere, ketiv) if qere in text else text
    return [(scroll_letters(part), mark) for part, mark in cut_at_marks(text, inner)]
