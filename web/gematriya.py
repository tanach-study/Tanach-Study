"""Hebrew numerals (gematriya), ported from lib/gematriya.js.

The Gatsby site used the "gematriya" library by Eyal Schachter (MIT). This is a
port of its number-to-letters direction with the options the site used
(punctuate and geresh on), so the output matches character for character.
"""

_LETTERS: dict[int, str] = {
    0: "",
    1: "א",
    2: "ב",
    3: "ג",
    4: "ד",
    5: "ה",
    6: "ו",
    7: "ז",
    8: "ח",
    9: "ט",
    10: "י",
    20: "כ",
    30: "ל",
    40: "מ",
    50: "נ",
    60: "ס",
    70: "ע",
    80: "פ",
    90: "צ",
    100: "ק",
    200: "ר",
    300: "ש",
    400: "ת",
    500: "תק",
    600: "תר",
    700: "תש",
    800: "תת",
    900: "תתק",
    1000: "תתר",
}

GERESH = "׳"
GERSHAYIM = "״"


def _letters_for(digit: str, position: int) -> str:
    value = int(digit) * 10**position
    if value > 1000:
        return _letters_for(digit, position - 3)
    return _LETTERS[value]


def gematriya(number: int | str) -> str:
    """Return number as Hebrew numerals, e.g. 15 -> "ט״ו" and 3 -> "ג׳"."""
    digits = str(number)[::-1]
    text = "".join(reversed([_letters_for(d, i) for i, d in enumerate(digits)]))
    text = text.replace("יה", "טו").replace("יו", "טז")
    chars = list(text)
    if len(chars) == 1:
        chars.append(GERESH)
    elif len(chars) > 1:
        chars.insert(len(chars) - 1, GERSHAYIM)
    return "".join(chars)
