"""The searchable form of a question or a transcript passage.

Hebrew is matched without ניקוד and טעמים (and with final letters folded), so a
question typed without vowels finds a passage transcribed with them and the
other way round. English is lower-cased. Punctuation becomes a space.
"""

import hashlib
import re

# Points and cantillation marks, U+0591 to U+05C7, except the maqaf (U+05BE),
# which joins words and so becomes a space like any other punctuation.
_MARKS = re.compile(r"[\u0591-\u05bd\u05bf-\u05c7]")
_FINALS = str.maketrans({"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ"})
_NOT_WORD = re.compile(r"[^\w\u05d0-\u05ea]+")
# Words too common to tell passages apart (English and Hebrew)
STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "he",
        "her",
        "his",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "she",
        "so",
        "that",
        "the",
        "their",
        "there",
        "they",
        "this",
        "to",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "you",
        "את",
        "של",
        "על",
        "אל",
        "מה",
        "למה",
        "זה",
        "הוא",
        "היא",
        "לא",
        "כי",
        "גמ",
        "אמ",
        "עמ",
        "יש",
    }
)


def search_text(text: str) -> str:
    """`text` with marks stripped, final letters folded, lower case and single
    spaces: the form stored in `TranscriptChunk.search_text` and searched."""
    plain = _MARKS.sub("", text).translate(_FINALS).lower()
    return " ".join(_NOT_WORD.sub(" ", plain).split())


def words(text: str) -> list[str]:
    """The words of `text` worth matching on (no stop words, no single letters)."""
    return [
        word
        for word in search_text(text).split()
        if len(word) > 1 and word not in STOP_WORDS
    ]


def question_hash(text: str) -> str:
    """The same for the same question however it is typed (the 7-day answer
    cache key, `Question.normalized_hash`)."""
    return hashlib.sha256(search_text(text).encode()).hexdigest()
