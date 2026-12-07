"""The 39 books of Tanach as the text files hold them: where each lives, what
it is called in English and Hebrew, and the spellings people type for it."""

from dataclasses import dataclass

from tssite.library.hebrew import SEFER_NAMES

TORAH_NAMES = {
    "bereshit": "בראשית",
    "shemot": "שמות",
    "vayikra": "ויקרא",
    "bemidbar": "במדבר",
    "devarim": "דברים",
}


@dataclass(frozen=True)
class BookInfo:
    key: str
    file: str
    english: str
    hebrew: str
    aliases: tuple[str, ...]
    part: int = 0
    """1 or 2 for the first and second of a pair (Samuel, Kings, Chronicles)."""
    family: str = ""
    """What a pair has in common ("samuel"), so "Samuel 3" can offer both."""

    @property
    def scope(self) -> str:
        return {
            "torah": "torah",
            "neviim_rishonim": "neviim",
            "neviim_aharonim": "neviim",
            "tere_assar": "neviim",
        }.get(self.file, "ketuvim")


def _book(
    key: str,
    file: str,
    english: str,
    *aliases: str,
    part: int = 0,
    family: str = "",
) -> BookInfo:
    hebrew = TORAH_NAMES.get(key) or SEFER_NAMES[key]
    return BookInfo(key, file, english, hebrew, (english, key, *aliases), part, family)


BOOKS: tuple[BookInfo, ...] = (
    _book("bereshit", "torah", "Genesis", "bereshis", "beresheet", "gen", "gn"),
    _book("shemot", "torah", "Exodus", "shemos", "shmot", "ex", "exod"),
    _book("vayikra", "torah", "Leviticus", "vayikrah", "lev", "lv"),
    _book("bemidbar", "torah", "Numbers", "bamidbar", "num", "nm"),
    _book("devarim", "torah", "Deuteronomy", "dvarim", "deut", "dt"),
    _book("yehoshua", "neviim_rishonim", "Joshua", "yehoshuah", "josh", "jos"),
    _book("shofetim", "neviim_rishonim", "Judges", "shoftim", "shophetim", "judg"),
    _book(
        "shemuel1",
        "neviim_rishonim",
        "I Samuel",
        "1 samuel",
        "shmuel aleph",
        "shmuel alef",
        "shemuel aleph",
        "samuel 1",
        "1 sam",
        part=1,
        family="samuel",
    ),
    _book(
        "shemuel2",
        "neviim_rishonim",
        "II Samuel",
        "2 samuel",
        "shmuel bet",
        "shmuel beit",
        "shemuel bet",
        "samuel 2",
        "2 sam",
        part=2,
        family="samuel",
    ),
    _book(
        "melachim1",
        "neviim_rishonim",
        "I Kings",
        "1 kings",
        "melakhim aleph",
        "melachim aleph",
        "kings 1",
        "1 kgs",
        part=1,
        family="kings",
    ),
    _book(
        "melachim2",
        "neviim_rishonim",
        "II Kings",
        "2 kings",
        "melakhim bet",
        "melachim bet",
        "kings 2",
        "2 kgs",
        part=2,
        family="kings",
    ),
    _book(
        "yeshayahu",
        "neviim_aharonim",
        "Isaiah",
        "yishayahu",
        "yeshayah",
        "isa",
    ),
    _book("yirmiyahu", "neviim_aharonim", "Jeremiah", "yirmiyah", "jer"),
    _book("yehezkel", "neviim_aharonim", "Ezekiel", "yechezkel", "yehezkiel", "ezek"),
    _book("hoshea", "tere_assar", "Hosea", "hos"),
    _book("yoel", "tere_assar", "Joel"),
    _book("amos", "tere_assar", "Amos"),
    _book("ovadia", "tere_assar", "Obadiah", "ovadiah", "obad"),
    _book("yonah", "tere_assar", "Jonah", "jon"),
    _book("michah", "tere_assar", "Micah", "mikha", "mic"),
    _book("nahum", "tere_assar", "Nahum", "nachum"),
    _book("habakuk", "tere_assar", "Habakkuk", "chavakuk", "havakuk", "hab"),
    _book("sephania", "tere_assar", "Zephaniah", "tzefaniah", "zefaniah", "zeph"),
    _book("hagai", "tere_assar", "Haggai", "chagai"),
    _book("zecharia", "tere_assar", "Zechariah", "zechariah", "zekharia", "zech"),
    _book("malachi", "tere_assar", "Malachi", "mal"),
    _book(
        "divre-hayamim-1",
        "ketuvim",
        "I Chronicles",
        "1 chronicles",
        "divrei hayamim aleph",
        "dibre hayamim aleph",
        "divre hayamim aleph",
        "chronicles 1",
        "1 chron",
        part=1,
        family="chronicles",
    ),
    _book(
        "divre-hayamim-2",
        "ketuvim",
        "II Chronicles",
        "2 chronicles",
        "divrei hayamim bet",
        "dibre hayamim bet",
        "divre hayamim bet",
        "chronicles 2",
        "2 chron",
        part=2,
        family="chronicles",
    ),
    _book("tehillim", "ketuvim", "Psalms", "tehilim", "tehillim", "psalm", "ps"),
    _book("mishle", "ketuvim", "Proverbs", "mishlei", "prov"),
    _book("iyov", "ketuvim", "Job", "iyob"),
    _book(
        "shir-hashirim",
        "ketuvim",
        "Song of Songs",
        "shir hashirim",
        "song of solomon",
        "canticles",
    ),
    _book("ruth", "ketuvim", "Ruth", "rut"),
    _book("eichah", "ketuvim", "Lamentations", "eicha", "eikha", "lam"),
    _book("kohelet", "ketuvim", "Ecclesiastes", "koheleth", "qohelet", "eccl"),
    _book("esther", "ketuvim", "Esther", "est"),
    _book("daniel", "ketuvim", "Daniel", "dan"),
    _book("ezra", "ketuvim", "Ezra"),
    _book("nehemya", "ketuvim", "Nehemiah", "nehemyah", "neh"),
)

BY_KEY = {book.key: book for book in BOOKS}

SEFARIA_NAMES = {book.key: book.english for book in BOOKS}
