"""Talmud Study: the masechtot and dapim of the Talmud.

These come from the TalmudStudy table, not Class, and the dafim are numbers.
"""

from tssite.models import TalmudStudy

from .catalog import js_key_order


def masechet_path(seder, masechet):
    return f"/talmud-study/masechet/{seder}/{masechet}/"


def daf_path(seder, masechet, daf):
    return f"/talmud-study/dapim/{seder}/{masechet}/{daf}/"


def talmud_studies():
    """Talmud recordings without test classes, in the database's own order."""
    return TalmudStudy.objects.exclude(teacher__lname="Testing").select_related(
        "teacher", "seder_sponsor", "masechet_sponsor", "daf_sponsor"
    )


def by_daf(records):
    """Sort by daf like gatsby-node.js did; ties keep the database's order."""
    return sorted(records, key=lambda record: record.daf)


def masechet_records(seder, masechet):
    return by_daf(talmud_studies().filter(seder=seder, masechet=masechet))


def daf_records(seder, masechet, daf):
    try:
        number = int(daf)
    except ValueError:
        return []
    return by_daf(talmud_studies().filter(seder=seder, masechet=masechet, daf=number))


def daf_order(seder, masechet):
    """The dapim of a masechet as the strings the page URLs use, in order."""
    dapim = (
        talmud_studies()
        .filter(seder=seder, masechet=masechet)
        .values_list("daf", flat=True)
    )
    return js_key_order(str(daf) for daf in dapim)


def sefaria_link(masechet, daf):
    """Link to the daf's text on Sefaria (only some masechtot are mapped)."""
    base = "https://www.sefaria.org"
    names = {"berachot": "Berakhot", "shabbat": "Shabbat", "eruvin": "Eruvin"}
    if masechet in names:
        return f"{base}/{names[masechet]}.{daf}a?lang=bi"
    return f"{base}/texts/Talmud"
