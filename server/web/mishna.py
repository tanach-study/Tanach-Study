"""Mishna Study: the sedarim, masechtot and perakim of the Mishna."""

from . import texts
from .catalog import classes, js_key_order, with_teachers

MISHNA_DIVISION = "mishna"


def masechet_path(seder, masechet):
    return f"/mishna-study/masechet/{seder}/{masechet}/"


def perek_path(seder, masechet, perek):
    return f"/mishna-study/perek/{seder}/{masechet}/{perek}/"


def mishna_classes():
    return classes().filter(division=MISHNA_DIVISION)


def masechet_order(seder):
    """The masechtot of one seder, in order (neighbors never cross sedarim)."""
    sections = mishna_classes().filter(segment=seder).values_list("section", flat=True)
    return list(dict.fromkeys(sections))


def masechet_records(seder, masechet):
    return list(with_teachers(mishna_classes().filter(segment=seder, section=masechet)))


def perek_records(seder, masechet, perek):
    return list(
        with_teachers(
            mishna_classes().filter(segment=seder, section=masechet, unit=perek)
        )
    )


def perek_order(seder, masechet):
    units = (
        mishna_classes()
        .filter(segment=seder, section=masechet)
        .values_list("unit", flat=True)
    )
    return js_key_order(units)


def perek_text(seder, masechet, perek):
    """(hebrew mishnayot, english mishnayot) of one perek, as lists of strings."""
    book = texts.load_text_file("mishna", seder.replace(" ", "_")).get(masechet) or {}
    index = texts.chapter_index(perek)
    if index is None:
        return [], []
    hebrew = book.get("hebrew") or []
    english = book.get("english") or []
    return (
        hebrew[index] if index < len(hebrew) else [],
        english[index] if index < len(english) else [],
    )


def mishna_verses(hebrew, english):
    """What the three text layouts show: one row per Hebrew mishna.

    Unlike Tanach, the Mishna text did not stop the parallel layout at the
    shorter language, so a missing English mishna is shown empty.
    """
    rows = []
    for i, text in enumerate(hebrew):
        rows.append(
            {
                "number": i + 1,
                "hebrew_number": texts.gematriya(i + 1),
                "hebrew": text,
                "english": english[i] if i < len(english) else "",
            }
        )
    return rows
