"""How transcript text is read: its language, the form search matches, the
words of a pasuk (for word timings) and how a time is written."""

import re
import unicodedata

_HEBREW_LETTER = re.compile(r"[\u05d0-\u05ea]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
# Vowels, טעמים and the other marks over and under the letters (not maqaf,
# sof pasuk or the punctuation, which become spaces below)
_MARKS = re.compile(r"[\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7]")
_BREAKS = re.compile(r"[\u05be\u05c0\u05c3\u05c6\u05f3\u05f4]")
_NOT_WORD = re.compile(r"[^\w]+")


def language_of(text: str) -> str:
    """ "he" for a line with only Hebrew letters, "en" for one with none, and
    "mixed" for the rest (the player gives it `dir="auto"`)."""
    hebrew = len(_HEBREW_LETTER.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    if hebrew and not latin:
        return "he"
    if latin and not hebrew:
        return "en"
    if not hebrew and not latin:
        return "en"
    return "mixed"


def search_form(text: str) -> str:
    """The text as search compares it: no vowels or טעמים, maqaf and geresh as
    spaces, lower case, punctuation gone, single spaces. Final letters stay as
    written (as in the phrase search, spec 27)."""
    text = unicodedata.normalize("NFC", text)
    text = _MARKS.sub("", text)
    text = _BREAKS.sub(" ", text)
    text = _NOT_WORD.sub(" ", text.casefold()).replace("_", " ")
    return " ".join(text.split())


def verse_words(text: str) -> list[str]:
    """The words of a pasuk as word timings count them (`WordTiming.word_index`).

    Split on white space only, so a maqaf-joined pair (כָּל־הָעָם) is ONE word,
    a paseq (׀) or a sof pasuk stays with the word before it, and no word is
    ever cut inside a letter and its marks. A bracketed ketiv/qere note and a
    paragraph letter (פ or ס standing alone) are not words. The page's script
    (word-follow.js) counts the same way.
    """
    words = []
    for token in text.split():
        bare = _MARKS.sub("", token)
        if bare in {"׀", "פ", "ס", "{פ}", "{ס}"} or bare.startswith(("[", "(")):
            continue
        words.append(token)
    return words


def clock(ms: int) -> str:
    """12:05 or 1:02:03, for a time in a class."""
    seconds = max(ms, 0) // 1000
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def parse_clock(text: str) -> int | None:
    """The milliseconds in "12:05", "1:02:03" or "75.5" (seconds), or None."""
    parts = text.strip().split(":")
    if not parts or len(parts) > 3:
        return None
    total = 0.0
    for part in parts:
        try:
            value = float(part)
        except ValueError:
            return None
        if value < 0 or value != value:
            return None
        total = total * 60 + value
    return round(total * 1000)


def vtt_time(ms: int) -> str:
    """A WebVTT cue time: 00:01:02.345."""
    ms = max(ms, 0)
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"
