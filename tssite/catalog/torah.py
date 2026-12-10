"""Parasha Study: the Torah's sefarim and parashot.

Queries and the text for the Torah pages. The text rules reproduce Tanach.jsx
and Torah.jsx from the Gatsby site.
"""

import re

from django.db.models import QuerySet

from tssite.library.api import BookText, gematriya, texts
from tssite.media.api import Recording

from .catalog import TrackUnit, lessons, recordings, slugs, where
from .lessons import Lesson

TORAH_DIVISION = "torah"


def sefer_path(sefer: str) -> str:
    return f"/parasha-study/sefarim/{sefer}/"


def parasha_path(sefer: str, parasha: str) -> str:
    return f"/parasha-study/perakim/{sefer}/{parasha}/"


def torah_classes() -> QuerySet[Recording]:
    return where(recordings(), division=TORAH_DIVISION)


def sefer_order() -> list[str]:
    """The five sefarim of the Torah, in order."""
    return list(dict.fromkeys(slugs(torah_classes(), "section")))


def sefer_records(sefer: str) -> list[Lesson]:
    return lessons(where(torah_classes(), section=sefer))


def parasha_records(sefer: str, parasha: str) -> list[Lesson]:
    return lessons(where(torah_classes(), section=sefer, unit=parasha))


def parasha_order(sefer: str) -> list[str]:
    """The parashot of a sefer, in order (parashot are named, not numbered)."""
    units = slugs(where(torah_classes(), section=sefer), "unit")
    return list(dict.fromkeys(units))


def to_title_case(value: str) -> str:
    """Port of toTitleCase in TorahPerekItem.jsx, quirks included.

    Only the first hyphen becomes a space, and a word is "\\w\\S*", so a name
    with two hyphens keeps the second: "acharei-mot-kedoshim" becomes
    "Acharei Mot-kedoshim".
    """
    value = str(value).replace("-", " ", 1)
    return re.sub(
        r"\w\S*",
        lambda m: m.group()[0].upper() + m.group()[1:].lower(),
        value,
        flags=re.ASCII,
    )


def _js_text(value: str | None) -> str:
    """How a JavaScript template literal prints a possibly missing value."""
    return "undefined" if value in (None, "") else str(value)


def _positive(value: str | None) -> bool:
    if value is None:
        return False
    try:
        return float(value) > 0
    except ValueError:
        return False


def part_label(part: Lesson) -> str:
    """The text next to "Part N:" in the list of parts of a parasha."""
    title = part.part_title
    if not title:
        return ""
    start, end = part.start_chapter, part.end_chapter
    if not (_positive(start) and _positive(end)):
        return title
    start_verse, end_verse = _js_text(part.start_verse), _js_text(part.end_verse)
    if start == end:
        portion = f"({_js_text(start)}:{start_verse}-{end_verse})"
    else:
        portion = f"({_js_text(start)}:{start_verse} - {_js_text(end)}:{end_verse})"
    return f"{title} {portion}"


def _int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def part_range(part: Lesson) -> tuple[int, int, int | None] | None:
    """(start chapter, end chapter, end verse) of a part, or None if unusable.

    A part can have chapter 0 (the data has one with 0:0 to 0:0, which the
    Gatsby site shows as a chapter heading with no verses).
    """
    start, end = _int(part.start_chapter), _int(part.end_chapter)
    if start is None or end is None or start < 0 or end < start:
        return None
    return start, end, _int(part.end_verse)


def is_visible(
    chapter: int,
    verse: int | None,
    selected_range: tuple[int, int, int | None] | None,
) -> bool:
    """Whether a verse (or, with verse None, a chapter heading) is shown.

    A part shows its chapters from verse 1 of the first one: the Gatsby site
    compared a number with the start chapter as a string, so its start verse
    never applied. The end verse of the last chapter does apply.
    """
    if selected_range is None:
        return False
    start, end, end_verse = selected_range
    if not start <= chapter <= end:
        return False
    if verse is None or chapter < end or end_verse is None:
        return True
    return verse <= end_verse


def torah_text(
    sefer: str, parts: list[Lesson], selected_index: int
) -> list[dict[str, object]]:
    """The chapters and verses of a parasha for the three text layouts.

    Every chapter that any part covers is included, with each verse tagged for
    the page script, which shows only the verses of the selected part.
    """
    ranges = [part_range(part) for part in parts]
    usable = [r for r in ranges if r is not None]
    if not usable:
        return []
    first = min(r[0] for r in usable)
    last = max(r[1] for r in usable)

    book = texts.load_text_file("tanach", TORAH_DIVISION).get(sefer) or BookText()
    hebrew = book.hebrew
    english = book.english
    selected = ranges[selected_index] if selected_index < len(ranges) else None

    chapters: list[dict[str, object]] = []
    for number in range(first, last + 1):
        # (chapter 0 has no verses; a negative index must not wrap around)
        hebrew_verses = hebrew[number - 1] if 0 <= number - 1 < len(hebrew) else []
        english_verses = english[number - 1] if 0 <= number - 1 < len(english) else []
        verses: list[dict[str, object]] = []
        for j, text in enumerate(hebrew_verses):
            verses.append(
                {
                    "number": j + 1,
                    "hebrew_number": gematriya(j + 1),
                    "hebrew": text,
                    # The Hebrew verses decide how many are shown; a missing
                    # English verse is empty
                    "english": english_verses[j] if j < len(english_verses) else "",
                    "visible": is_visible(number, j + 1, selected),
                }
            )
        chapters.append(
            {
                "number": number,
                "hebrew_number": gematriya(number),
                "visible": is_visible(number, None, selected),
                "verses": verses,
            }
        )
    return chapters


def parasha_parts(sefer: str, parasha: str) -> list[TrackUnit]:
    """The numbered parts (1 to 6) of a parasha's first series, in order: one
    step each, one recording each."""
    rows = (
        where(torah_classes(), section=sefer, unit=parasha)
        .exclude(teacher__lname="Testing")
        .order_by(
            "series__sequence",
            "series__slug",
            "part__sequence",
            "part__slug",
            "date",
            "id",
        )
        .values_list("id", "part__unit_id", "series_id", "part__slug")
    )
    series: int | None = None
    parts: dict[str, TrackUnit] = {}
    for recording_id, unit_id, series_id, part in rows:
        if not part.isdigit():
            continue
        if series is None:
            series = series_id
        if series_id == series and part not in parts:
            parts[part] = TrackUnit(unit_id=unit_id, recording_ids=(recording_id,))
    return [parts[k] for k in sorted(parts, key=int)]
