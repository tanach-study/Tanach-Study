"""Talmud Study: the masechtot and dapim of the Talmud.

The Talmud is a corpus of its own (seder, masechet, daf), and the dafim are numbers.
"""

import datetime
from dataclasses import dataclass

from django.db.models import QuerySet
from hdate import HDate

from tssite.library.api import gematriya
from tssite.media.api import Recording

from .catalog import (
    IMPORTED_TALMUD_SERIES,
    TrackUnit,
    js_key_order,
    talmud_lessons,
    talmud_recordings,
)
from .lessons import TalmudLesson

SALEM_SERIES = "salem-archive"
# R. Joseph Salem's own show, for the dapim after his archive ends
SALEM_SHOW = "https://open.spotify.com/show/3Fyauiyjm2iqFdoK5jRHcc"


@dataclass(frozen=True)
class Masechet:
    """A masechet of the Daf Yomi cycle, with its names in each source."""

    seder: str
    slug: str  # the site's slug (as the Mishna pages spell it)
    title: str  # English title on the site
    hebrew: str
    daf_yomi: str  # hdate's name (HDate.daf_yomi_repr)
    archive: str  # the Internet Archive id part (rabbi-joseph-salem-daf-yomi-<x>-<daf>)
    sefaria: str
    last_daf: int


# The Daf Yomi cycle in order (Shekalim from the Yerushalmi; Meilah includes
# Kinnim, Tamid and Middot as the cycle numbers them)
MASECHTOT: tuple[Masechet, ...] = (
    Masechet("zeraim", "berachot", "Berachot", "ברכות", "Berachos", "berachot", "Berakhot", 64),
    Masechet("moed", "shabbat", "Shabbat", "שבת", "Shabbos", "shabbat", "Shabbat", 157),
    Masechet("moed", "eruvin", "Eruvin", "עירובין", "Eruvin", "eruvin", "Eruvin", 105),
    Masechet("moed", "pesahim", "Pesachim", "פסחים", "Pesachim", "pesachim", "Pesachim", 121),
    Masechet("moed", "shekalim", "Shekalim", "שקלים", "Shekalim", "shekalim", "Jerusalem_Talmud_Shekalim", 22),
    Masechet("moed", "yoma", "Yoma", "יומא", "Yoma", "yoma", "Yoma", 88),
    Masechet("moed", "sukka", "Sukkah", "סוכה", "Succah", "sukkah", "Sukkah", 56),
    Masechet("moed", "besa", "Beitzah", "ביצה", "Beitzah", "beitzah", "Beitzah", 40),
    Masechet("moed", "rosh-hashana", "Rosh Hashanah", "ראש השנה", "Rosh Hashanah", "rosh-hashanah", "Rosh_Hashanah", 35),
    Masechet("moed", "taanit", "Taanit", "תענית", "Taanis", "taanit", "Taanit", 31),
    Masechet("moed", "megilla", "Megillah", "מגילה", "Megillah", "megillah", "Megillah", 32),
    Masechet("moed", "moed-katan", "Moed Katan", "מועד קטן", "Moed Katan", "moed-katan", "Moed_Katan", 29),
    Masechet("moed", "hagiga", "Chagigah", "חגיגה", "Chagigah", "chagigah", "Chagigah", 27),
    Masechet("nashim", "yevamot", "Yevamot", "יבמות", "Yevamos", "yevamot", "Yevamot", 122),
    Masechet("nashim", "ketubot", "Ketubot", "כתובות", "Kesubos", "ketubot", "Ketubot", 112),
    Masechet("nashim", "nedarim", "Nedarim", "נדרים", "Nedarim", "nedarim", "Nedarim", 91),
    Masechet("nashim", "nazir", "Nazir", "נזיר", "Nazir", "nazir", "Nazir", 66),
    Masechet("nashim", "sota", "Sotah", "סוטה", "Sotah", "sotah", "Sotah", 49),
    Masechet("nashim", "gittin", "Gittin", "גיטין", "Gittin", "gittin", "Gittin", 90),
    Masechet("nashim", "kidushin", "Kiddushin", "קידושין", "Kiddushin", "kiddushin", "Kiddushin", 82),
    Masechet("nezikin", "bava-kamma", "Bava Kamma", "בבא קמא", "Bava Kamma", "bava-kamma", "Bava_Kamma", 119),
    Masechet("nezikin", "bava-metzia", "Bava Metzia", "בבא מציעא", "Bava Metzia", "bava-metzia", "Bava_Metzia", 119),
    Masechet("nezikin", "bava-batra", "Bava Batra", "בבא בתרא", "Bava Basra", "bava-batra", "Bava_Batra", 176),
    Masechet("nezikin", "sanhedrin", "Sanhedrin", "סנהדרין", "Sanhedrin", "sanhedrin", "Sanhedrin", 113),
    Masechet("nezikin", "makkot", "Makkot", "מכות", "Makkos", "makkot", "Makkot", 24),
    Masechet("nezikin", "shevuot", "Shevuot", "שבועות", "Shevuos", "shevuot", "Shevuot", 49),
    Masechet("nezikin", "avoda-zara", "Avodah Zarah", "עבודה זרה", "Avodah Zarah", "avodah-zarah", "Avodah_Zarah", 76),
    Masechet("nezikin", "horayot", "Horayot", "הוריות", "Horayos", "horayot", "Horayot", 14),
    Masechet("kadashim", "zevahim", "Zevachim", "זבחים", "Zevachim", "zevachim", "Zevachim", 120),
    Masechet("kadashim", "menahot", "Menachot", "מנחות", "Menachos", "menachot", "Menachot", 110),
    Masechet("kadashim", "hullin", "Chullin", "חולין", "Chullin", "chullin", "Chullin", 142),
    Masechet("kadashim", "bechorot", "Bechorot", "בכורות", "Bechoros", "bechorot", "Bekhorot", 61),
    Masechet("kadashim", "arachin", "Arachin", "ערכין", "Arachin", "arachin", "Arakhin", 34),
    Masechet("kadashim", "temura", "Temurah", "תמורה", "Temurah", "temurah", "Temurah", 34),
    Masechet("kadashim", "keritot", "Keritot", "כריתות", "Kereisos", "keritot", "Keritot", 28),
    Masechet("kadashim", "meila", "Meilah", "מעילה", "Meilah", "meilah", "Meilah", 37),
    Masechet("taharot", "nidda", "Niddah", "נדה", "Niddah", "niddah", "Niddah", 73),
)  # fmt: skip

_BY_SLUG = {m.slug: m for m in MASECHTOT}
_BY_DAF_YOMI = {m.daf_yomi: m for m in MASECHTOT}
BY_ARCHIVE = {m.archive: m for m in MASECHTOT}


def masechet_of(slug: str) -> Masechet | None:
    return _BY_SLUG.get(slug)


def masechet_path(seder: str, masechet: str) -> str:
    return f"/talmud-study/masechet/{seder}/{masechet}/"


def daf_path(seder: str, masechet: str, daf: str) -> str:
    return f"/talmud-study/dapim/{seder}/{masechet}/{daf}/"


def talmud_studies() -> QuerySet[Recording]:
    """Talmud recordings without test classes, in the order they were made,
    with the imported archives (R. Joseph Salem's)."""
    return talmud_recordings(include_imported=True)


def by_daf(records: list[TalmudLesson]) -> list[TalmudLesson]:
    """Sort by daf like gatsby-node.js did; ties keep the order they were made in."""
    return sorted(records, key=lambda record: record.daf)


def _of(seder: str, masechet: str) -> QuerySet[Recording]:
    return talmud_studies().filter(
        part__unit__book__group__slug=seder, part__unit__book__slug=masechet
    )


def masechet_records(seder: str, masechet: str) -> list[TalmudLesson]:
    return by_daf(talmud_lessons(_of(seder, masechet)))


def salem_first(records: list[TalmudLesson]) -> list[TalmudLesson]:
    """R. Joseph Salem's Sephardic reading first (Jesse's rule), then the rest
    in their order; a second voice from an imported feed (Soffer) last."""

    def rank(record: TalmudLesson) -> int:
        if record.series == SALEM_SERIES:
            return 0
        return 2 if record.series in IMPORTED_TALMUD_SERIES else 1

    return sorted(records, key=rank)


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
    """Link to the daf's text on Sefaria."""
    base = "https://www.sefaria.org"
    known = _BY_SLUG.get(masechet)
    if known is not None:
        return f"{base}/{known.sefaria}.{daf}a?lang=bi"
    return f"{base}/texts/Talmud"


def daf_yomi(day: datetime.date) -> tuple[Masechet, int]:
    """The day's daf in the Daf Yomi cycle (every day, Shabbat and Yom Tov too)."""
    mesechta, daf = HDate(day).daf_yomi_repr
    return _BY_DAF_YOMI[str(mesechta.name.english)], int(daf)


def daf_label(masechet: Masechet, daf: int) -> str:
    return f"{masechet.title} {daf}"


def daf_label_he(masechet: Masechet, daf: int) -> str:
    """ "ערכין ב": Hebrew letters, no numerals in the same run."""
    letters = gematriya(daf).replace("׳", "").replace("״", "")
    return f"{masechet.hebrew} {letters}"


def daf_step(masechet: Masechet, daf: int) -> TrackUnit | None:
    """One step for a daf: its unit with every recording, Salem first."""
    records = daf_records(masechet.seder, masechet.slug, str(daf))
    if not records:
        return None
    unit_id = (
        Recording.objects.filter(pk=records[0].id)
        .values_list("part__unit_id", flat=True)
        .first()
    )
    if unit_id is None:  # pragma: no cover - a recording always has a part
        return None
    return TrackUnit(unit_id=unit_id, recording_ids=tuple(r.id for r in records))


def masechet_units(slug: str) -> list[TrackUnit]:
    """Own pace: one step per recorded daf of a masechet, in order (Salem first)."""
    masechet = _BY_SLUG.get(slug)
    if masechet is None:
        return []
    rows = (
        _of(masechet.seder, masechet.slug)
        .order_by("id")
        .values_list("id", "part__unit_id", "part__unit__slug", "series__slug")
    )
    by_unit: dict[int, list[tuple[int, str]]] = {}
    numbers: dict[int, int] = {}
    for rec_id, unit_id, unit_slug, series in rows:
        by_unit.setdefault(unit_id, []).append((rec_id, series))
        numbers[unit_id] = int(unit_slug) if unit_slug.isdigit() else 0
    steps: list[TrackUnit] = []
    for unit_id in sorted(by_unit, key=lambda u: numbers[u]):
        recs = sorted(by_unit[unit_id], key=lambda r: r[1] != SALEM_SERIES)
        steps.append(
            TrackUnit(unit_id=unit_id, recording_ids=tuple(r for r, _ in recs))
        )
    return steps


def recorded_masechtot() -> list[Masechet]:
    """The masechtot that have at least one recording, in cycle order."""
    present = set(
        talmud_studies().values_list("part__unit__book__slug", flat=True).distinct()
    )
    return [m for m in MASECHTOT if m.slug in present]


def learned_dapim(unit_ids: set[int]) -> list[tuple[Masechet, set[int]]]:
    """The masechtot with dapim among `unit_ids` (a learner's learned units),
    in cycle order, with the daf numbers learned."""
    rows = (
        Recording.objects.filter(
            part__unit_id__in=unit_ids, part__unit__book__group__corpus__key="talmud"
        )
        .values_list("part__unit__book__slug", "part__unit__slug")
        .distinct()
    )
    by_slug: dict[str, set[int]] = {}
    for slug, daf in rows:
        if daf.isdigit():
            by_slug.setdefault(slug, set()).add(int(daf))
    return [(m, by_slug[m.slug]) for m in MASECHTOT if m.slug in by_slug]
