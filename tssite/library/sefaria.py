"""Links to a perek of Nach on Sefaria, for when the site has no class or no text
for it, and as a "read it there" link under the text."""

from urllib.parse import quote

# By the slugs the library uses (tssite/library/data/tanach/*.json)
SEFARIA_BOOKS: dict[str, str] = {
    "bereshit": "Genesis",
    "shemot": "Exodus",
    "vayikra": "Leviticus",
    "bemidbar": "Numbers",
    "devarim": "Deuteronomy",
    "yehoshua": "Joshua",
    "shofetim": "Judges",
    "shemuel1": "I Samuel",
    "shemuel2": "II Samuel",
    "melachim1": "I Kings",
    "melachim2": "II Kings",
    "yeshayahu": "Isaiah",
    "yirmiyahu": "Jeremiah",
    "yehezkel": "Ezekiel",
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
}


def sefaria_url(sefer: str, perek: str) -> str | None:
    """The perek on Sefaria, Hebrew and English side by side, or None for a
    sefer this table does not know."""
    book = SEFARIA_BOOKS.get(sefer)
    if book is None or not perek.isdigit():
        return None
    return (
        f"https://www.sefaria.org/{quote(book.replace(' ', '_'))}.{int(perek)}?lang=bi"
    )


def sefaria_book(sefer: str) -> str | None:
    """Sefaria's name for a book, spelled for a link ("I_Samuel"), or None."""
    book = SEFARIA_BOOKS.get(sefer)
    return quote(book.replace(" ", "_")) if book else None
