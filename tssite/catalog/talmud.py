"""Talmud Study: the masechtot and dapim of the Talmud.

The Talmud is a corpus of its own (seder, masechet, daf), and the dafim are numbers.
"""

from dataclasses import dataclass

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
    return salem_first(
        by_daf(
            talmud_lessons(_of(seder, masechet).filter(part__unit__slug=str(number)))
        )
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


@dataclass(frozen=True)
class DafYomiMasechet:
    """Where the site keeps a masechet of the Daf Yomi cycle."""

    seder: str
    # The site's slugs that may hold it, most likely first (the Mishna pages'
    # spelling, then Hebcal's)
    slugs: tuple[str, ...]
    title: str
    # Sefaria's name for the daf ("Berakhot" gives Berakhot.2a), or a whole text
    # (a Sefaria path with an underscore-joined corpus) when it has no dapim
    sefaria: str
    by_daf: bool = True


def _m(
    seder: str, slugs: str, title: str, sefaria: str, by_daf: bool = True
) -> DafYomiMasechet:
    return DafYomiMasechet(seder, tuple(slugs.split()), title, sefaria, by_daf)


# Hebcal's English name of each masechet of the cycle, in its order (Kinnim,
# Tamid and Middot are dapim 23 to 37 of Meilah's place in the cycle)
DAF_YOMI_MASECHTOT: dict[str, DafYomiMasechet] = {
    "Berachot": _m("zeraim", "berachot berakhot", "Berachot", "Berakhot"),
    "Shabbat": _m("moed", "shabbat", "Shabbat", "Shabbat"),
    "Eruvin": _m("moed", "eruvin", "Eruvin", "Eruvin"),
    "Pesachim": _m("moed", "pesahim pesachim", "Pesachim", "Pesachim"),
    "Shekalim": _m("moed", "shekalim", "Shekalim", "Jerusalem_Talmud_Shekalim", False),
    "Yoma": _m("moed", "yoma", "Yoma", "Yoma"),
    "Sukkah": _m("moed", "sukka sukkah", "Sukkah", "Sukkah"),
    "Beitzah": _m("moed", "besa beitza beitzah", "Beitzah", "Beitzah"),
    "Rosh Hashana": _m("moed", "rosh-hashana rosh-hashanah", "Rosh Hashanah", "Rosh_Hashanah"),
    "Taanit": _m("moed", "taanit", "Taanit", "Taanit"),
    "Megillah": _m("moed", "megilla megillah", "Megillah", "Megillah"),
    "Moed Katan": _m("moed", "moed-katan", "Moed Katan", "Moed_Katan"),
    "Chagigah": _m("moed", "hagiga chagigah", "Chagigah", "Chagigah"),
    "Yevamot": _m("nashim", "yevamot", "Yevamot", "Yevamot"),
    "Ketubot": _m("nashim", "ketubot", "Ketubot", "Ketubot"),
    "Nedarim": _m("nashim", "nedarim", "Nedarim", "Nedarim"),
    "Nazir": _m("nashim", "nazir", "Nazir", "Nazir"),
    "Sotah": _m("nashim", "sota sotah", "Sotah", "Sotah"),
    "Gitin": _m("nashim", "gittin gitin", "Gittin", "Gittin"),
    "Kiddushin": _m("nashim", "kidushin kiddushin", "Kiddushin", "Kiddushin"),
    "Baba Kamma": _m("nezikin", "bava-kamma baba-kamma", "Bava Kamma", "Bava_Kamma"),
    "Baba Metzia": _m("nezikin", "bava-metzia baba-metzia", "Bava Metzia", "Bava_Metzia"),
    "Baba Batra": _m("nezikin", "bava-batra baba-batra", "Bava Batra", "Bava_Batra"),
    "Sanhedrin": _m("nezikin", "sanhedrin", "Sanhedrin", "Sanhedrin"),
    "Makkot": _m("nezikin", "makkot", "Makkot", "Makkot"),
    "Shevuot": _m("nezikin", "shevuot", "Shevuot", "Shevuot"),
    "Avodah Zarah": _m("nezikin", "avoda-zara avodah-zarah", "Avodah Zarah", "Avodah_Zarah"),
    "Horayot": _m("nezikin", "horayot", "Horayot", "Horayot"),
    "Zevachim": _m("kadashim", "zevahim zevachim", "Zevachim", "Zevachim"),
    "Menachot": _m("kadashim", "menahot menachot", "Menachot", "Menachot"),
    "Chullin": _m("kadashim", "hullin chullin", "Chullin", "Chullin"),
    "Bechorot": _m("kadashim", "bechorot bekhorot", "Bechorot", "Bekhorot"),
    "Arachin": _m("kadashim", "arachin arakhin", "Arachin", "Arakhin"),
    "Temurah": _m("kadashim", "temura temurah", "Temurah", "Temurah"),
    "Keritot": _m("kadashim", "keritot", "Keritot", "Keritot"),
    "Meilah": _m("kadashim", "meila meilah", "Meilah", "Meilah"),
    "Kinnim": _m("kadashim", "kinnim meila", "Kinnim", "Mishnah_Kinnim", False),
    "Tamid": _m("kadashim", "tamid meila", "Tamid", "Tamid"),
    "Midot": _m("kadashim", "middot midot meila", "Middot", "Mishnah_Middot", False),
    "Niddah": _m("taharot", "nidda niddah", "Niddah", "Niddah"),
}  # fmt: skip


def is_salem(lesson: TalmudLesson) -> bool:
    """R. Joseph Salem's Sephardic reading, the default for every daf."""
    teacher = lesson.teacher
    return (
        teacher is not None
        and teacher.fname.strip().lower() == "joseph"
        and teacher.lname.strip().lower() == "salem"
    )


def salem_first(records: list[TalmudLesson]) -> list[TalmudLesson]:
    """R. Joseph Salem's reading first; the rest keep their order."""
    return sorted(records, key=lambda record: not is_salem(record))


def daf_yomi_records(masechet: str, daf: int) -> list[TalmudLesson]:
    """The recordings of a Daf Yomi daf (`masechet` as Hebcal names it), Salem's
    first, from the first of the site's slugs that has any."""
    known = DAF_YOMI_MASECHTOT.get(masechet)
    if known is None:
        return []
    found = talmud_lessons(
        talmud_studies().filter(
            part__unit__book__slug__in=known.slugs, part__unit__slug=str(daf)
        )
    )
    for slug in known.slugs:
        records = [record for record in found if record.masechet == slug]
        if records:
            return salem_first(records)
    return []


def daf_yomi_sefaria(masechet: str, daf: int) -> str:
    """The daf's text on Sefaria (the whole text when it is not split in dapim)."""
    base = "https://www.sefaria.org"
    known = DAF_YOMI_MASECHTOT.get(masechet)
    if known is None:
        return f"{base}/texts/Talmud"
    if not known.by_daf:
        return f"{base}/{known.sefaria}?lang=bi"
    return f"{base}/{known.sefaria}.{daf}a?lang=bi"
