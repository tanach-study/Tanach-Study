"""The Hebrew text with טעמים from "Miqra according to the Masorah" (MAM), as
Sefaria publishes it (CC BY-SA 4.0): turning one verse of its markup into plain
text, a paragraph mark and the ketiv/qere pairs.

Nothing is changed in the Hebrew itself: the cantillation marks (U+0591 to
U+05AF), the meteg, the maqaf and the vowels pass through exactly. Only the
markup around them is taken out.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

Mark = Literal["petucha", "setuma", "none"]

_FOOTNOTE = re.compile(
    r'<sup class="footnote-marker">.*?</sup>\s*<i class="footnote">.*?</i>', re.S
)
# The ketiv is in parentheses and the qere in brackets, in either order
_KETIV_QERE = re.compile(
    r'<span class="mam-kq">\s*<span class="mam-kq-k">\((?P<k>[^)]*)\)</span>\s*'
    r'<span class="mam-kq-q">\[(?P<q>[^\]]*)\]</span>\s*</span>'
    r'|<span class="mam-kq">\s*<span class="mam-kq-q">\[(?P<q2>[^\]]*)\]</span>\s*'
    r'<span class="mam-kq-k">\((?P<k2>[^)]*)\)</span>\s*</span>'
)
# The same without the spans (a few verses of Nach)
_KETIV_QERE_PLAIN = re.compile(
    r"\((?P<k>[^)]*)\)[\s\u05be]*\[(?P<q>[^\]]*)\]"
    r"|\[(?P<q2>[^\]]*)\][\s\u05be]*\((?P<k2>[^)]*)\)"
)
# Written and not read (in parentheses) or read and not written (in brackets)
_KETIV_ONLY = re.compile(r"\((?P<k>[^)]*)\)")
_QERE_ONLY = re.compile(r"\[(?P<q>[^\]]*)\]")
_PARAGRAPH = re.compile(
    r'(?:&nbsp;|\s)*<span class="mam-spi-(?P<kind>pe|samekh)">\{[פס]\}</span>(?:<br>)?'
)
# Stand-ins for a paragraph mark while the verse is split into words
_PE = "\ue000"
_SAMEKH = "\ue001"
_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")
_ENTITIES = {"&nbsp;": " ", "&thinsp;": " "}

TEAMIM_FIRST = "\u0591"
TEAMIM_LAST = "\u05af"


@dataclass(frozen=True)
class Verse:
    """A verse of MAM: its text, the paragraph mark after it, the paragraph
    marks inside it (as the number of words before each) and its ketiv/qere."""

    text: str
    mark: Mark
    ketiv_qere: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    inner: tuple[tuple[int, Mark], ...] = field(default_factory=tuple)


def clean_verse(raw: str) -> Verse:
    """One verse of MAM without its markup."""
    text = _FOOTNOTE.sub("", raw)
    pairs: list[tuple[str, str]] = []

    def keep_qere(match: re.Match[str]) -> str:
        ketiv = match.group("k") or match.group("k2")
        qere = match.group("q") or match.group("q2")
        pairs.append((ketiv, qere))
        return qere

    text = _KETIV_QERE.sub(keep_qere, text)
    text = _PARAGRAPH.sub(
        lambda m: f" {_PE if m.group('kind') == 'pe' else _SAMEKH} ", text
    )
    text = _TAG.sub("", text)
    for entity, plain in _ENTITIES.items():
        text = text.replace(entity, plain)
    text = _KETIV_QERE_PLAIN.sub(keep_qere, text)

    def written_not_read(match: re.Match[str]) -> str:
        pairs.append((match.group("k"), ""))
        return ""

    def read_not_written(match: re.Match[str]) -> str:
        pairs.append(("", match.group("q")))
        return match.group("q")

    text = _KETIV_ONLY.sub(written_not_read, text)
    text = _QERE_ONLY.sub(read_not_written, text)
    text = re.sub("\u05be{2,}", "\u05be", text)
    words: list[str] = []
    marks: list[tuple[int, Mark]] = []
    for token in text.split():
        if token in (_PE, _SAMEKH):
            marks.append((len(words), "petucha" if token == _PE else "setuma"))
        else:
            words.append(token)
    # a mark after the last word ends the verse; any other is inside it
    mark: Mark = "none"
    inner: list[tuple[int, Mark]] = []
    for position, kind in marks:
        if position >= len(words):
            mark = kind
        else:
            inner.append((position, kind))
    return Verse(" ".join(words), mark, tuple(pairs), tuple(inner))


def strip_teamim(text: str) -> str:
    """The same text without the cantillation marks U+0591 to U+05AF (the
    vowels, meteg and maqaf stay). The page does the same in the browser."""
    return "".join(c for c in text if not TEAMIM_FIRST <= c <= TEAMIM_LAST)


# Vowel points, shin and sin dots, qamats qatan and the meteg-like points; not the
# maqaf (U+05BE), paseq (U+05C0), sof pasuq (U+05C3) or nun hafukha (U+05C6),
# which are punctuation and stay.
_NIKUD = frozenset(
    [chr(c) for c in range(0x05B0, 0x05BE)]
    + ["\u05bf", "\u05c1", "\u05c2", "\u05c4", "\u05c5", "\u05c7"]
)


def strip_nikud(text: str) -> str:
    """The same text without vowels and cantillation (what "vowels off" shows;
    the page does the same in the browser)."""
    return "".join(
        c for c in text if c not in _NIKUD and not TEAMIM_FIRST <= c <= TEAMIM_LAST
    )
