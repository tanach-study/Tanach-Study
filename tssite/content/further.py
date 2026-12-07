"""Go further: the good tools outside the site, linked from a perek, a mishna
or a daf with a line on what each one is (links and synopses only: nothing is
embedded, copied or republished).

Two kinds of link. *Computed* ones are built from the address pattern of the
other site (Sefaria, AlHaTorah, hatanakh.com, 929, Koren...). *Curated* ones are
`ExternalLink` rows that staff map by hand (R. Alex Israel's episode on the
perek, a Har Etzion shiur...), shown only when published. A resource whose
`permission` is "none" is never linked, computed or curated.

Order: Tanach Study's own, then Sephardic teachers and institutions, then the
other curated links, then the computed tools.
"""

from dataclasses import dataclass
from functools import cache
from urllib.parse import quote

from django.db.models import Q

from tssite.content.models import ExternalLink, ExternalResource, Status
from tssite.library.api import BOOKS, BookInfo, chapter_count, sefaria_book

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")

OWN_RESOURCES = ("tanach-study",)
SEPHARDIC_RESOURCES = ("birkat-moshe", "sabato")

SEFARIA = "https://www.sefaria.org"
KOREN_VERSION = "The_Koren_Jerusalem_Bible"


@dataclass(frozen=True)
class FurtherLink:
    resource: str  # key of the ExternalResource
    credit: str
    title: str
    url: str
    synopsis: str
    language: str = "en"
    curated: bool = False

    @property
    def is_hebrew(self) -> bool:
        return self.language == "he"


# --- the order the other sites number the books in -------------------------

# Chronicles closes the Ketuvim here, as 929 numbers them (checked against
# 929.org.il: page 568 is Psalms 1, page 929 is II Chronicles 36)
_KETUVIM_LAST = ("divre-hayamim-1", "divre-hayamim-2")


@cache
def standard_order() -> tuple[BookInfo, ...]:
    return (
        *(b for b in BOOKS if b.key not in _KETUVIM_LAST),
        *(b for b in BOOKS if b.key in _KETUVIM_LAST),
    )


def _book(sefer: str) -> BookInfo | None:
    return next((b for b in BOOKS if b.key == sefer), None)


def hatanakh_book_number(sefer: str) -> int | None:
    """Herzog's zero-based number of a book: Genesis 0, Joshua 5, II Kings 10
    (the Torah and Joshua to II Kings are checked; the later ones follow the
    same order and are not)."""
    for index, book in enumerate(standard_order()):
        if book.key == sefer:
            return index
    return None


def chapter_number_929(sefer: str, perek: int) -> int | None:
    """The 929 page number: chapters counted from Genesis 1 as 1 to II
    Chronicles 36 as 929."""
    before = 0
    for book in standard_order():
        if book.key == sefer:
            return before + perek if 1 <= perek <= chapter_count(book) else None
        before += chapter_count(book)
    return None


ALHATORAH_NAMES: dict[str, str] = {
    "bereshit": "Bereshit",
    "shemot": "Shemot",
    "vayikra": "Vayikra",
    "bemidbar": "Bemidbar",
    "devarim": "Devarim",
    "yehoshua": "Yehoshua",
    "shofetim": "Shofetim",
    "shemuel1": "Shemuel_I",
    "shemuel2": "Shemuel_II",
    "melachim1": "Melakhim_I",
    "melachim2": "Melakhim_II",
    "yeshayahu": "Yeshayahu",
    "yirmiyahu": "Yirmeyahu",
    "yehezkel": "Yechezkel",
    "hoshea": "Hoshea",
    "yoel": "Yoel",
    "amos": "Amos",
    "ovadia": "Ovadyah",
    "yonah": "Yonah",
    "michah": "Mikhah",
    "nahum": "Nachum",
    "habakuk": "Chavakkuk",
    "sephania": "Tzefanyah",
    "hagai": "Chaggai",
    "zecharia": "Zekharyah",
    "malachi": "Malakhi",
    "divre-hayamim-1": "Divrei_HaYamim_I",
    "divre-hayamim-2": "Divrei_HaYamim_II",
    "tehillim": "Tehillim",
    "mishle": "Mishlei",
    "iyov": "Iyyov",
    "shir-hashirim": "Shir_HaShirim",
    "ruth": "Rut",
    "eichah": "Eikhah",
    "kohelet": "Kohelet",
    "esther": "Esther",
    "daniel": "Daniel",
    "ezra": "Ezra",
    "nehemya": "Nechemyah",
}

# The Kollel Iyun Hadaf folders that exist (each answered with a page on
# dafyomi.co.il); the other masechtot link to the site's front page
KOLLEL_IYUN_HADAF: dict[str, str] = {
    "berachot": "berachos",
    "shabbat": "shabbos",
    "eruvin": "eruvin",
    "pesahim": "pesachim",
    "shekalim": "shekalim",
    "yoma": "yoma",
    "besa": "beitzah",
    "taanit": "taanis",
    "hagiga": "chagigah",
    "yevamot": "yevamos",
    "nedarim": "nedarim",
    "nazir": "nazir",
    "sota": "sotah",
    "sanhedrin": "sanhedrin",
    "shevuot": "shevuos",
    "zevahim": "zevachim",
    "menahot": "menachos",
    "temura": "temurah",
    "meila": "meilah",
}
KOLLEL_HOME = "https://www.dafyomi.co.il/"


# --- 3D: the Mishkan and the Mikdash (spec 45) -----------------------------

# The Mishkan is in the Torah, which the site presents by parasha: Terumah to Pekudei
# (Ki Tisa is in, for the altar of incense and the Kiyor). The Mikdash is in Nach, by
# perek. Links show on these pages only.
MISHKAN_PARASHOT = ("teruma", "tetzave", "ki-tisa", "vayakhel", "pekude")
MIKDASH_PERAKIM = {"melachim1": (6, 7), "yehezkel": tuple(range(40, 49))}
VIRTUAL_MISHKAN = "https://alhatorah.org/Parashat_Terumah/VirtualMishkan"
BETH_HAMIKDASH = "https://bethhamikdach.com/"
PLAYTIME613 = "https://www.playtime613.com/"


def three_d_parasha_links(sefer: str, parasha: str) -> list[FurtherLink]:
    """The Mishkan in 3D, on the parashot Terumah to Pekudei and no others."""
    if sefer != "shemot" or parasha not in MISHKAN_PARASHOT:
        return []
    return _blocked_filter(
        [
            FurtherLink(
                "virtual-mishkan",
                "AlHaTorah",
                "See the Mishkan in 3D",
                VIRTUAL_MISHKAN,
                "Navigable 3D models of the Mishkan, its structure and its vessels "
                "(by David Rabinowitz), showing the different ways to read the "
                "details the Torah leaves open.",
            ),
            FurtherLink(
                "playtime613",
                "Playtime613",
                "For kids: Jewish games and apps",
                PLAYTIME613,
                "Games and apps for children. Not about this parasha in particular, "
                "and some are paid.",
            ),
        ]
    )


def _blocked_filter(links: list[FurtherLink]) -> list[FurtherLink]:
    blocked = _blocked()
    return [link for link in links if link.resource not in blocked]


def three_d_links(sefer: str, perek: int) -> list[FurtherLink]:
    """The Beit HaMikdash in 3D, on Melachim Aleph 6-7 and Yechezkel 40-48."""
    if perek not in MIKDASH_PERAKIM.get(sefer, ()):
        return []
    return [
        FurtherLink(
            "bethhamikdach",
            "Beit HaMikdach",
            "Walk through the Beit HaMikdash in 3D",
            BETH_HAMIKDASH,
            "The Temple rebuilt in three dimensions to the measures of the "
            "Mishna: free, no install, and you walk in on foot (in French, "
            "English and Hebrew).",
        )
    ]


# --- computed links --------------------------------------------------------


def perek_links(
    sefer: str, perek: str, *, steinsaltz: bool = False, three_d: bool = False
) -> list[FurtherLink]:
    """The tools that have a page for this perek, from its address pattern."""
    book = _book(sefer)
    if book is None or not perek.isdigit():
        return []
    number = int(perek)
    if not 1 <= number <= chapter_count(book):
        return []
    links: list[FurtherLink] = []
    name = sefaria_book(sefer)
    if name:
        links.append(
            FurtherLink(
                "sefaria",
                "Sefaria",
                "Read it on Sefaria with the commentaries",
                f"{SEFARIA}/{name}.{number}?lang=bi",
                "The perek in Hebrew and English side by side, with Rashi and the "
                "other classic commentators a tap away.",
            )
        )
    alhatorah = ALHATORAH_NAMES.get(sefer)
    if alhatorah:
        links.append(
            FurtherLink(
                "alhatorah",
                "AlHaTorah",
                "The perek with the Mikraot Gedolot on AlHaTorah",
                f"https://mg.alhatorah.org/Tanakh/{alhatorah}/{number}",
                "The text with the classic commentators laid out as on the page of "
                "a Mikraot Gedolot; choose which ones to show.",
            )
        )
    index = hatanakh_book_number(sefer)
    if index is not None:
        links.append(
            FurtherLink(
                "hatanakh",
                "Herzog College (hatanakh.com)",
                "The perek on hatanakh.com",
                f"https://www.hatanakh.com/en/tanach/{index}.{number - 1}.0",
                "Herzog College's page for the perek: the text with commentary and "
                "shiurim by its faculty.",
            )
        )
        links.append(
            FurtherLink(
                "hatanakh",
                "Herzog College (hatanakh.com)",
                "Map of the places in Tanakh",
                "https://www.hatanakh.com/en/map",
                "Herzog's interactive map of the Land of Israel in each era; pick "
                "this book and perek in its filter to see where it happens.",
            )
        )
    page = chapter_number_929(sefer, number)
    if page is not None:
        links.append(
            FurtherLink(
                "929",
                "929: Tanakh Together",
                "The perek on 929",
                f"https://www.929.org.il/page/{page}",
                "One perek a day, with an audio reading and short pieces by "
                "teachers (in Hebrew).",
                language="he",
            )
        )
    if name:
        links.append(
            FurtherLink(
                "koren",
                "Koren Publishers Jerusalem, on Sefaria",
                "The Koren Jerusalem Bible, English",
                f"{SEFARIA}/{name}.{number}?lang=bi&ven={KOREN_VERSION}",
                "The Koren English translation beside the Hebrew text.",
            )
        )
    if steinsaltz and name:
        links.append(
            FurtherLink(
                "steinsaltz",
                "Steinsaltz Center, on Sefaria",
                "Steinsaltz on this perek",
                f"{SEFARIA}/Steinsaltz_on_{name}.{number}.1",
                "Rabbi Adin Even-Israel Steinsaltz's plain-language commentary, "
                "verse by verse.",
            )
        )
    if three_d:
        links = [*three_d_links(sefer, number), *links]
    return links


def mishna_links(sefaria_name: str, perek: int) -> list[FurtherLink]:
    """The tools for a perek of Mishna. `sefaria_name` is Sefaria's name for the
    masechet ("Berakhot", "Pirkei Avot")."""
    if not sefaria_name or perek < 1:
        return []
    title = quote(
        sefaria_name.replace(" ", "_")
        if sefaria_name == "Pirkei Avot"
        else f"Mishnah_{sefaria_name.replace(' ', '_')}"
    )
    base = f"{SEFARIA}/{title}.{perek}?lang=bi"
    return [
        FurtherLink(
            "sefaria",
            "Sefaria",
            "The Mishna on Sefaria",
            base,
            "The perek in Hebrew and English, with its commentaries.",
        ),
        FurtherLink(
            "bartenura",
            "Sefaria",
            "Bartenura, in English",
            f"{base}&with=Bartenura",
            "Rav Ovadiah of Bartenura's classic commentary on the perek, with "
            "an English explanation.",
        ),
        FurtherLink(
            "mishnah-yomit",
            "Mishnah Yomit, on Sefaria",
            "Mishnah Yomit",
            f"{base}&with=Mishnah%20Yomit",
            "A short plain-English explanation of each mishna.",
        ),
    ]


def daf_links(masechet: str) -> list[FurtherLink]:
    """The tools for a daf of a masechet of the Talmud (by the site's slug)."""
    folder = KOLLEL_IYUN_HADAF.get(masechet)
    url = f"{KOLLEL_HOME}{folder}/index.htm" if folder else KOLLEL_HOME
    return [
        FurtherLink(
            "kollel-iyun-hadaf",
            "Kollel Iyun Hadaf (D.A.F.), Yerushalayim",
            "Study aids for the masechet from Kollel Iyun Hadaf",
            url,
            "Insights, background, review questions and quizzes for each daf "
            "of the masechet, in English.",
        )
    ]


# --- curated links ---------------------------------------------------------


def _blocked() -> set[str]:
    """Keys of the resources we have no permission to link to."""
    return set(
        ExternalResource.objects.filter(
            permission=ExternalResource.Permission.NONE
        ).values_list("key", flat=True)
    )


def _curated(where: Q) -> list[FurtherLink]:
    links = (
        ExternalLink.objects.filter(where, status=Status.PUBLISHED)
        .exclude(resource__kind=ExternalResource.Kind.TEACHER)
        .exclude(resource__permission=ExternalResource.Permission.NONE)
        .select_related("resource")
    )
    return [
        FurtherLink(
            link.resource.key,
            link.resource.credit or link.resource.name,
            link.title or link.resource.name,
            link.url,
            link.synopsis.strip(),
            language=link.language,
            curated=True,
        )
        for link in links
    ]


def _rank(link: FurtherLink) -> int:
    if link.resource in OWN_RESOURCES:
        return 0
    if link.resource in SEPHARDIC_RESOURCES:
        return 1
    return 2 if link.curated else 3


def _arranged(
    computed: list[FurtherLink], curated: list[FurtherLink]
) -> list[FurtherLink]:
    blocked = _blocked()
    both = [link for link in [*curated, *computed] if link.resource not in blocked]
    return sorted(both, key=_rank)  # stable: staff's order, then the tools'


def for_perek(
    sefer: str, perek: str, *, steinsaltz: bool = False, three_d: bool = False
) -> list[FurtherLink]:
    """Everything linked from a perek of Nach, in order."""
    here = Q(
        unit__slug=perek,
        unit__book__slug=sefer,
        unit__book__group__corpus__key__in=NACH,
    )
    # a series on the whole sefer (Har Etzion's, Birkat Moshe's) belongs to each perek
    whole = Q(
        book__slug=sefer,
        book__group__corpus__key__in=NACH,
        unit__isnull=True,
        mishna_ref="",
        daf_ref="",
    )
    return _arranged(
        perek_links(sefer, perek, steinsaltz=steinsaltz, three_d=three_d),
        _curated(here | whole),
    )


def for_mishna(masechet: str, sefaria_name: str, perek: str) -> list[FurtherLink]:
    """Everything linked from a perek of Mishna ("berachot", "Berakhot", "1")."""
    ref = f"{masechet}.{perek}"
    where = Q(mishna_ref=ref) | Q(mishna_ref__startswith=f"{ref}.")
    computed = mishna_links(sefaria_name, int(perek)) if perek.isdigit() else []
    return _arranged(computed, _curated(where))


def for_daf(masechet: str, daf: str) -> list[FurtherLink]:
    """Everything linked from a daf of the Talmud ("berachot", "2")."""
    return _arranged(daf_links(masechet), _curated(Q(daf_ref=f"{masechet}.{daf}")))
