"""Hebrew names for the learner's pages: the sefarim of Nach and their perakim."""

from .gematriya import gematriya

# By the slugs the library uses (tssite/library/data/tanach/*.json)
SEFER_NAMES: dict[str, str] = {
    "yehoshua": "יהושע",
    "shofetim": "שופטים",
    "shemuel1": "שמואל א",
    "shemuel2": "שמואל ב",
    "melachim1": "מלכים א",
    "melachim2": "מלכים ב",
    "yeshayahu": "ישעיהו",
    "yirmiyahu": "ירמיהו",
    "yehezkel": "יחזקאל",
    "hoshea": "הושע",
    "yoel": "יואל",
    "amos": "עמוס",
    "ovadia": "עובדיה",
    "yonah": "יונה",
    "michah": "מיכה",
    "nahum": "נחום",
    "habakuk": "חבקוק",
    "sephania": "צפניה",
    "hagai": "חגי",
    "zecharia": "זכריה",
    "malachi": "מלאכי",
    "divre-hayamim-1": "דברי הימים א",
    "divre-hayamim-2": "דברי הימים ב",
    "tehillim": "תהלים",
    "mishle": "משלי",
    "iyov": "איוב",
    "shir-hashirim": "שיר השירים",
    "ruth": "רות",
    "eichah": "איכה",
    "kohelet": "קהלת",
    "esther": "אסתר",
    "daniel": "דניאל",
    "ezra": "עזרא",
    "nehemya": "נחמיה",
}


def perek_name(sefer: str, perek: str) -> str:
    """The perek's Hebrew name (yehoshua 1 is יהושע א׳), or "" if the sefer has
    none here."""
    name = SEFER_NAMES.get(sefer)
    if not name:
        return ""
    return f"{name} {gematriya(int(perek))}" if perek.isdigit() else name
