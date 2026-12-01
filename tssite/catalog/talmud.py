"""Talmud Study: the masechtot and dapim of the Talmud.

The Talmud is a corpus of its own (seder, masechet, daf), and the dafim are numbers.
"""

from django.db.models import QuerySet

from tssite.media.api import Recording

from .catalog import js_key_order, talmud_lessons, talmud_recordings
from .lessons import TalmudLesson


def masechet_path(seder: str, masechet: str) -> str:
    return f"/talmud-study/masechet/{seder}/{masechet}/"


def daf_path(seder: str, masechet: str, daf: str) -> str:
    return f"/talmud-study/dapim/{seder}/{masechet}/{daf}/"


def talmud_studies() -> QuerySet[Recording]:
    """Talmud recordings without test classes, in the order they were made."""
    return talmud_recordings()


def by_daf(records: list[TalmudLesson]) -> list[TalmudLesson]:
    """Sort by daf like gatsby-node.js did; ties keep the order they were made in."""
    return sorted(records, key=lambda record: record.daf)


def _of(seder: str, masechet: str) -> QuerySet[Recording]:
    return talmud_studies().filter(
        part__unit__book__group__slug=seder, part__unit__book__slug=masechet
    )


def masechet_records(seder: str, masechet: str) -> list[TalmudLesson]:
    return by_daf(talmud_lessons(_of(seder, masechet)))


def daf_records(seder: str, masechet: str, daf: str) -> list[TalmudLesson]:
    try:
        number = int(daf)
    except ValueError:
        return []
    return by_daf(
        talmud_lessons(_of(seder, masechet).filter(part__unit__slug=str(number)))
    )


def daf_order(seder: str, masechet: str) -> list[str]:
    """The dapim of a masechet as the strings the page URLs use, in order."""
    dapim = _of(seder, masechet).values_list("part__unit__slug", flat=True)
    return js_key_order(dapim)


def sefaria_link(masechet: str, daf: str | int) -> str:
    """Link to the daf's text on Sefaria (only some masechtot are mapped)."""
    base = "https://www.sefaria.org"
    names = {"berachot": "Berakhot", "shabbat": "Shabbat", "eruvin": "Eruvin"}
    if masechet in names:
        return f"{base}/{names[masechet]}.{daf}a?lang=bi"
    return f"{base}/texts/Talmud"
