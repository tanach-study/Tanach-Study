"""Parasha Study: the Torah's sefarim and parashot.

Queries and the text for the Torah pages. The text rules reproduce Tanach.jsx
and Torah.jsx from the Gatsby site.
"""

import re

from . import texts
from .catalog import classes, with_teachers
from .gematriya import gematriya

TORAH_DIVISION = "torah"


def sefer_path(sefer):
    return f"/parasha-study/sefarim/{sefer}/"


def parasha_path(sefer, parasha):
    return f"/parasha-study/perakim/{sefer}/{parasha}/"


def torah_classes():
    return classes().filter(division=TORAH_DIVISION)


def sefer_order():
    """The five sefarim of the Torah, in order."""
    return list(dict.fromkeys(torah_classes().values_list("section", flat=True)))


def sefer_records(sefer):
    return list(with_teachers(torah_classes().filter(section=sefer)))


def parasha_records(sefer, parasha):
    return list(with_teachers(torah_classes().filter(section=sefer, unit=parasha)))


def parasha_order(sefer):
    """The parashot of a sefer, in order (parashot are named, not numbered)."""
    units = torah_classes().filter(section=sefer).values_list("unit", flat=True)
    return list(dict.fromkeys(units))


def to_title_case(value):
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


def _js_text(value):
    """How a JavaScript template literal prints a possibly missing value."""
    return "undefined" if value in (None, "") else str(value)


def _positive(value):
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return False


def part_label(part):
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


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def part_range(part):
    """(start chapter, end chapter, end verse) of a part, or None if unusable.

    A part can have chapter 0 (the data has one with 0:0 to 0:0, which the
    Gatsby site shows as a chapter heading with no verses).
    """
    start, end = _int(part.start_chapter), _int(part.end_chapter)
    if start is None or end is None or start < 0 or end < start:
        return None
    return start, end, _int(part.end_verse)


def is_visible(chapter, verse, selected_range):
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


def torah_text(sefer, parts, selected_index):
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

    book = texts.load_text_file("tanach", TORAH_DIVISION).get(sefer) or {}
    hebrew = book.get("hebrew") or []
    english = book.get("english") or []
    selected = ranges[selected_index] if selected_index < len(ranges) else None

    chapters = []
    for number in range(first, last + 1):
        # (chapter 0 has no verses; a negative index must not wrap around)
        hebrew_verses = hebrew[number - 1] if 0 <= number - 1 < len(hebrew) else []
        english_verses = english[number - 1] if 0 <= number - 1 < len(english) else []
        verses = []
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
