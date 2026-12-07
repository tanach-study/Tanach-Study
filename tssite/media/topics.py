"""Topic tags of a recording: free, lower-case English, with an optional Hebrew
display name (extend TOPIC_HEBREW as the staff settle on their tags)."""

from collections.abc import Iterable

MAX_TOPICS = 12
MAX_TOPIC_LENGTH = 40

# Starter table: a tag not in here is shown in English only
TOPIC_HEBREW: dict[str, str] = {
    "courage": "אומץ",
    "leadership": "מנהיגות",
    "prayer": "תפילה",
    "covenant": "ברית",
    "kingship": "מלכות",
    "repentance": "תשובה",
    "prophecy": "נבואה",
    "idolatry": "עבודה זרה",
    "exile": "גלות",
    "redemption": "גאולה",
    "justice": "משפט",
    "faith": "אמונה",
    "land of israel": "ארץ ישראל",
    "miracles": "ניסים",
    "teshuva": "תשובה",
}


def normalize_topics(raw: str | Iterable[str]) -> list[str]:
    """Tags from a comma, semicolon or newline separated string (or a list):
    trimmed, English lower-cased, no repeats, in the order given."""
    if isinstance(raw, str):
        for separator in (";", "\n", "|"):
            raw = raw.replace(separator, ",")
        parts: Iterable[str] = raw.split(",")
    else:
        parts = raw
    found: list[str] = []
    for part in parts:
        tag = " ".join(str(part).split()).casefold()[:MAX_TOPIC_LENGTH]
        if tag and tag not in found:
            found.append(tag)
    return found[:MAX_TOPICS]


def topic_hebrew(tag: str) -> str:
    return TOPIC_HEBREW.get(tag, "")
