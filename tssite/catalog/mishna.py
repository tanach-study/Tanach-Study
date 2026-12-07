"""Mishna Study: the sedarim, masechtot and perakim of the Mishna."""

from dataclasses import dataclass
from functools import cache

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


# English (Sefaria and Hebcal) masechet names -> the site's masechet slugs
ENGLISH_NAMES: dict[str, str] = {
    "Berakhot": "berachot", "Peah": "peah", "Demai": "demai", "Kilayim": "kilayim",
    "Sheviit": "sheviit", "Terumot": "terumot", "Maasrot": "maasrot",
    "Maaser Sheni": "maaser-sheni", "Challah": "halla", "Orlah": "orla",
    "Bikkurim": "bikurim", "Shabbat": "shabbat", "Eruvin": "eruvin",
    "Pesachim": "pesahim", "Shekalim": "shekalim", "Yoma": "yoma",
    "Sukkah": "sukka", "Beitzah": "besa", "Rosh Hashanah": "rosh-hashana",
    "Taanit": "taanit", "Megillah": "megilla", "Moed Katan": "moed-katan",
    "Chagigah": "hagiga", "Yevamot": "yevamot", "Ketubot": "ketubot",
    "Nedarim": "nedarim", "Nazir": "nazir", "Sotah": "sota", "Gittin": "gittin",
    "Kiddushin": "kidushin", "Bava Kamma": "bava-kamma",
    "Bava Metzia": "bava-metzia", "Bava Batra": "bava-batra",
    "Sanhedrin": "sanhedrin", "Makkot": "makkot", "Shevuot": "shevuot",
    "Eduyot": "eduyot", "Avodah Zarah": "avoda-zara", "Pirkei Avot": "avot", "Avot": "avot",
    "Horayot": "horayot", "Zevachim": "zevahim", "Menachot": "menahot",
    "Chullin": "hullin", "Bekhorot": "bechorot", "Arakhin": "arachin",
    "Temurah": "temura", "Keritot": "keritot", "Meilah": "meila",
    "Tamid": "tamid", "Middot": "middot", "Kinnim": "kinnim", "Kelim": "kelim",
    "Oholot": "ohalot", "Negaim": "negaim", "Parah": "para",
    "Tahorot": "taharot", "Mikvaot": "mikvaot", "Niddah": "nidda",
    "Makhshirin": "machshirin", "Zavim": "zavim", "Tevul Yom": "tevul-yom",
    "Yadayim": "yadayim", "Oktzin": "oktzin",
}  # fmt: skip

# The site's masechet slugs -> Hebrew names
HEBREW_NAMES: dict[str, str] = {
    "berachot": "ברכות", "peah": "פאה", "demai": "דמאי", "kilayim": "כלאים",
    "sheviit": "שביעית", "terumot": "תרומות", "maasrot": "מעשרות",
    "maaser-sheni": "מעשר שני", "halla": "חלה", "orla": "ערלה", "bikurim": "ביכורים",
    "shabbat": "שבת", "eruvin": "עירובין", "pesahim": "פסחים", "shekalim": "שקלים",
    "yoma": "יומא", "sukka": "סוכה", "besa": "ביצה", "rosh-hashana": "ראש השנה",
    "taanit": "תענית", "megilla": "מגילה", "moed-katan": "מועד קטן",
    "hagiga": "חגיגה", "yevamot": "יבמות", "ketubot": "כתובות", "nedarim": "נדרים",
    "nazir": "נזיר", "sota": "סוטה", "gittin": "גיטין", "kidushin": "קידושין",
    "bava-kamma": "בבא קמא", "bava-metzia": "בבא מציעא", "bava-batra": "בבא בתרא",
    "sanhedrin": "סנהדרין", "makkot": "מכות", "shevuot": "שבועות",
    "eduyot": "עדיות", "avoda-zara": "עבודה זרה", "avot": "אבות",
    "horayot": "הוריות", "zevahim": "זבחים", "menahot": "מנחות", "hullin": "חולין",
    "bechorot": "בכורות", "arachin": "ערכין", "temura": "תמורה",
    "keritot": "כריתות", "meila": "מעילה", "tamid": "תמיד", "middot": "מדות",
    "kinnim": "קנים", "kelim": "כלים", "ohalot": "אהלות", "negaim": "נגעים",
    "para": "פרה", "taharot": "טהרות", "mikvaot": "מקואות", "nidda": "נדה",
    "machshirin": "מכשירין", "zavim": "זבים", "tevul-yom": "טבול יום",
    "yadayim": "ידים", "oktzin": "עוקצין",
}  # fmt: skip


def hebrew_name(slug: str) -> str:
    return HEBREW_NAMES.get(slug, slug)


def slug_for_name(name: str) -> str | None:
    """The masechet slug of an English name ("Berakhot", "Peah"), or None."""
    return ENGLISH_NAMES.get(name.strip())


def seder_of(masechet: str) -> str | None:
    return next((s for s, m in masechet_slugs() if m == masechet), None)


SECOND_VOICE_SERIES = ("dana",)
SEDARIM = ("zeraim", "moed", "nashim", "nezikin", "kadashim", "taharot")


@dataclass(frozen=True)
class MishnaRef:
    """One mishna, in order, with the recording that teaches it (if any)."""

    seder: str
    masechet: str
    title: str
    perek: int
    mishna: int
    recording_id: int | None
    unit_id: int | None

    @property
    def label(self) -> str:
        return f"{self.title} {self.perek}:{self.mishna}"


def _title(slug: str) -> str:
    return slug.replace("-", " ").replace("_", " ").title()


@cache
def masechet_slugs() -> tuple[tuple[str, str], ...]:
    """(seder, masechet) of every masechet, in the order of the text files."""
    return tuple(
        (seder, masechet)
        for seder in SEDARIM
        for masechet in texts.load_text_file("mishna", seder)
    )


@cache
def _text_counts() -> tuple[tuple[str, str, int, int], ...]:
    """(seder, masechet, perek, mishnayot in it) from the site's texts."""
    rows: list[tuple[str, str, int, int]] = []
    for seder, masechet in masechet_slugs():
        book = texts.load_text_file("mishna", seder)[masechet]
        for index, chapter in enumerate(book.hebrew):
            rows.append((seder, masechet, index + 1, len(chapter)))
    return tuple(rows)


def mishna_total() -> int:
    """How many mishnayot the site's text has (Avot with its sixth perek)."""
    return sum(count for *_rest, count in _text_counts())


def mishna_sequence() -> list[MishnaRef]:
    """Every mishna of the six sedarim in order, with its recording: the first
    recording of the part numbered like the mishna (or of the whole perek)."""
    rows = (
        mishna_classes()
        .exclude(teacher__lname="Testing")
        # Jesse's recordings are the default voice; imported second voices
        # (R. Joseph Dana) are not part of the plan's playback
        .exclude(series__slug__in=SECOND_VOICE_SERIES)
        .order_by("series__sequence", "date", "id")
        .values_list(
            "id",
            "part__unit_id",
            "part__unit__book__group__slug",
            "part__unit__book__slug",
            "part__unit__slug",
            "part__slug",
            "part__unit__book__title",
        )
    )
    by_part: dict[tuple[str, str, str, str], tuple[int, int]] = {}
    titles: dict[str, str] = {}
    for rec_id, unit_id, seder, book, unit, part, title in rows:
        by_part.setdefault((seder, book, unit, part), (rec_id, unit_id))
        if title:
            titles.setdefault(book, title)
    sequence: list[MishnaRef] = []
    for seder, masechet, perek, count in _text_counts():
        whole = by_part.get((seder, masechet, str(perek), ""))
        for mishna in range(1, count + 1):
            found = by_part.get((seder, masechet, str(perek), str(mishna))) or whole
            sequence.append(
                MishnaRef(
                    seder=seder,
                    masechet=masechet,
                    title=titles.get(masechet, _title(masechet)),
                    perek=perek,
                    mishna=mishna,
                    recording_id=found[0] if found else None,
                    unit_id=found[1] if found else None,
                )
            )
    return sequence
