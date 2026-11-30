"""Mishna Study: the sedarim, masechtot and perakim of the Mishna."""

from django.db.models import QuerySet

from tssite.library.api import gematriya, texts
from tssite.media.api import Recording

from .catalog import js_key_order, lessons, recordings, slugs, where
from .lessons import Lesson

MISHNA_DIVISION = "mishna"


def masechet_path(seder: str, masechet: str) -> str:
    return f"/mishna-study/masechet/{seder}/{masechet}/"


def perek_path(seder: str, masechet: str, perek: str) -> str:
    return f"/mishna-study/perek/{seder}/{masechet}/{perek}/"


def mishna_classes() -> QuerySet[Recording]:
    return where(recordings(), division=MISHNA_DIVISION)


def masechet_order(seder: str) -> list[str]:
    """The masechtot of one seder, in order (neighbors never cross sedarim)."""
    sections = slugs(where(mishna_classes(), segment=seder), "section")
    return list(dict.fromkeys(sections))


def masechet_records(seder: str, masechet: str) -> list[Lesson]:
    return lessons(where(mishna_classes(), segment=seder, section=masechet))


def perek_records(seder: str, masechet: str, perek: str) -> list[Lesson]:
    return lessons(where(mishna_classes(), segment=seder, section=masechet, unit=perek))


def perek_order(seder: str, masechet: str) -> list[str]:
    units = slugs(where(mishna_classes(), segment=seder, section=masechet), "unit")
    return js_key_order(units)


def perek_text(seder: str, masechet: str, perek: str) -> tuple[list[str], list[str]]:
    """(hebrew mishnayot, english mishnayot) of one perek, as lists of strings."""
    book = texts.load_text_file("mishna", seder.replace(" ", "_")).get(masechet)
    index = texts.chapter_index(perek)
    return texts.chapter_lines(book, index), texts.english_chapter_lines(book, index)


def mishna_verses(hebrew: list[str], english: list[str]) -> list[texts.VerseRow]:
    """What the three text layouts show: one row per Hebrew mishna.

    Unlike Tanach, the Mishna text did not stop the parallel layout at the
    shorter language, so a missing English mishna is shown empty.
    """
    rows: list[texts.VerseRow] = []
    for i, text in enumerate(hebrew):
        rows.append(
            {
                "number": i + 1,
                "hebrew_number": gematriya(i + 1),
                "hebrew": text,
                "english": english[i] if i < len(english) else "",
            }
        )
    return rows
