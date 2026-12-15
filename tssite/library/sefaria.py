"""Turning Sefaria's exported Tanakh files into the text files in `data/tanach/`.

Used only by `manage.py import_sefaria_text`, which runs on a developer's
machine. The app itself never calls Sefaria: it reads the files that command
wrote. Pure functions, no network.

Sefaria exports each version of each book as JSON: a list of chapters, each a
list of verses, with a little HTML in the verses.
"""

import re
from pathlib import Path

# Where the text files are written and read.
TANACH_DIR = Path(__file__).resolve().parent / "data" / "tanach"

# Sefaria's titles for the books of the Tanakh, by the file (division) and slug
# this site uses for each. The order is the order of the Tanakh.
BOOKS: dict[str, dict[str, str]] = {
    "torah": {
        "bereshit": "Genesis",
        "shemot": "Exodus",
        "vayikra": "Leviticus",
        "bemidbar": "Numbers",
        "devarim": "Deuteronomy",
    },
    "neviim_rishonim": {
        "yehoshua": "Joshua",
        "shofetim": "Judges",
        "shemuel1": "I Samuel",
        "shemuel2": "II Samuel",
        "melachim1": "I Kings",
        "melachim2": "II Kings",
    },
    "neviim_aharonim": {
        "yeshayahu": "Isaiah",
        "yirmiyahu": "Jeremiah",
        "yehezkel": "Ezekiel",
    },
    "tere_assar": {
        "hoshea": "Hosea",
        "yoel": "Joel",
        "amos": "Amos",
        "ovadia": "Obadiah",
        "yonah": "Jonah",
        "michah": "Micah",
        "nahum": "Nahum",
        "habakuk": "Habakkuk",
        "sephania": "Zephaniah",
        "hagai": "Haggai",
        "zecharia": "Zechariah",
        "malachi": "Malachi",
    },
    "ketuvim": {
        "divre-hayamim-1": "I Chronicles",
        "divre-hayamim-2": "II Chronicles",
        "tehillim": "Psalms",
        "mishle": "Proverbs",
        "iyov": "Job",
        "shir-hashirim": "Song of Songs",
        "ruth": "Ruth",
        "eichah": "Lamentations",
        "kohelet": "Ecclesiastes",
        "esther": "Esther",
        "daniel": "Daniel",
        "ezra": "Ezra",
        "nehemya": "Nehemiah",
    },
}

# The versions the site uses, as Sefaria names them in its export.
HEBREW_VERSION = "Miqra according to the Masorah"
ENGLISH_VERSION = "The Holy Scriptures A New Translation JPS 1917"

_PARAGRAPH_MARK = re.compile(
    r"(?:&nbsp;|\s)*<span class=\"mam-spi-[a-z]+\">\{[פס]\}</span>"
)
_FOOTNOTE = re.compile(
    r'<sup class="footnote-marker">.*?</sup>\s*<i class="footnote">.*?</i>', re.S
)
# A word written one way and read another: (ketiv)[qere] or [qere](ketiv)
_KETIV_QERE = re.compile(
    r'<span class="mam-kq">\s*<span class="mam-kq-k">\((?P<k>[^)]*)\)</span>\s*'
    r'<span class="mam-kq-q">\[(?P<q>[^\]]*)\]</span>\s*</span>'
    r'|<span class="mam-kq">\s*<span class="mam-kq-q">\[(?P<q2>[^\]]*)\]</span>\s*'
    r'<span class="mam-kq-k">\((?P<k2>[^)]*)\)</span>\s*</span>'
)
# The same pair without the spans, and a word only written or only read
_KETIV_QERE_PLAIN = re.compile(
    r"\((?P<k>[^)]*)\)[\s־]*\[(?P<q>[^\]]*)\]"
    r"|\[(?P<q2>[^\]]*)\][\s־]*\((?P<k2>[^)]*)\)"
)
_KETIV_ONLY = re.compile(r"\([^)]*\)")
_QERE_ONLY = re.compile(r"\[(?P<q>[^\]]*)\]")
_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")
_DOUBLE_MAQAF = re.compile("־{2,}")
_ENTITIES = {"&nbsp;": " ", "&thinsp;": " ", "&amp;": "&"}


def _strip_markup(text: str) -> str:
    text = _TAG.sub("", text)
    for entity, plain in _ENTITIES.items():
        text = text.replace(entity, plain)
    return text


def clean_hebrew(raw: str) -> str:
    """One verse of Miqra according to the Masorah as plain text.

    Kept exactly: the letters, vowels, cantillation marks, meteg, maqaf and
    paseq. Taken out: footnotes, the HTML around words, the paragraph marks
    (פ and ס) and the written (ketiv) half of a ketiv/qere pair, so the text is
    what is read. A word written but not read is dropped.
    """
    text = _FOOTNOTE.sub("", raw)
    text = _PARAGRAPH_MARK.sub(" ", text)
    text = _KETIV_QERE.sub(lambda m: m.group("q") or m.group("q2"), text)
    text = _strip_markup(text)
    text = _KETIV_QERE_PLAIN.sub(lambda m: m.group("q") or m.group("q2"), text)
    text = _KETIV_ONLY.sub("", text)
    text = _QERE_ONLY.sub(lambda m: m.group("q"), text)
    text = _DOUBLE_MAQAF.sub("־", text)
    return _SPACES.sub(" ", text).strip()


_OPENING_QUOTE = re.compile(r"(?:(?<=^)|(?<=[\s(\u2014\[]))\u2019(?=\w)")
_LOST_SPACE_AFTER_PLURAL = re.compile(r"(?<=s)\u2019(?=[a-z]{2,})")
_LOST_SPACE_BEFORE_SENTENCE = re.compile(r"(?<=[a-z])\u2019(?=[A-Z][a-z])")


def repair_quotes(text: str) -> str:
    """Fix two things in Sefaria's JPS 1917 export, without changing a word.

    - An opening single quote is exported as a closing one (`\u2019Come`); it
      becomes an opening quote (`\u2018Come`).
    - The space after a closing quote or a plural possessive is missing
      (`hinds\u2019feet`); it is put back (`hinds\u2019 feet`). Possessives such as
      `God\u2019s` are left alone.
    """
    text = _OPENING_QUOTE.sub("\u2018", text)
    text = _LOST_SPACE_AFTER_PLURAL.sub("\u2019 ", text)
    return _LOST_SPACE_BEFORE_SENTENCE.sub("\u2019 ", text)


def clean_english(raw: str) -> str:
    """One verse of the JPS 1917 translation as plain text (a line break
    becomes a space, the quotes are repaired)."""
    text = raw.replace("<br>", " ")
    return repair_quotes(_SPACES.sub(" ", _strip_markup(text)).strip())
