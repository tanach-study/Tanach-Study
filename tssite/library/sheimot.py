"""שמות הקודש: the Names of God, changed for paper (spec 23, decision D-17).

A printout of the text is paper that may be thrown away, so on a printout the
Names are written the way many siddurim and sheets write them, and the page
needs no גניזה. `print_safe(text)` does that for Hebrew, `print_safe_english`
for the English translation. Screen pages never call them.

The Hebrew has vowels, so the rules read consonants and keep every vowel:

| Written | Printed | When |
| --- | --- | --- |
| יהוה (any pointing, with a prefix letter) | ה׳ | always |
| אלהים, אלהי…, אלוה | א־להים | always (also with ו ה ב ל כ מ ש in front) |
| אדני | אֲדֹ־נָי | only with the Name's vowel (נָ or נַ); אֲדֹנִי "my lord" is left |
| שדי | שַׁ־דַּי | only with a shin (שׁ) and no sin dot; שָׂדַי "my field" is left |
| אל | אֵ־ל | only before שדי, עליון, עולם, ראי, קנא, רחום, חי, נקמות, דעות, גבור, נורא, גדול, אמונה; never אֶל "to" or בית־אל |
| צבאות | צְ־בָאוֹת | only right after one of the Names above |
| יה | קָ־הּ | a word that is just יָהּ (also after ב), as in הַלְלוּ־יָהּ |

Whatever the table does not name is left alone: a missed Name is better than
damaged text. A rav must confirm the table, and the suffixed forms of אלהים
(אלהי, אלהיך, אלהינו…), which the spec does not list and which are included
here; D-17.
"""

import re

MAQAF = "\u05be"
GERESH = "׳"
_LETTER = re.compile("[\u05d0-\u05ea]")
# A word is a run of letters and marks; spaces, the maqaf and punctuation
# (sof pasuq, parenthesised notes) separate them
_WORD = re.compile("[\u05d0-\u05ea\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7]+")

SHIN_DOT, SIN_DOT = "\u05c1", "\u05c2"
QAMATS, PATAH, HIRIQ, TSERE, SEGOL = "\u05b8", "\u05b7", "\u05b4", "\u05b5", "\u05b6"
MAPPIQ = "\u05bc"

_PREFIXES = "והבלכמש"
# The Name that precedes צבאות
_BEFORE_TSEVAOT = ("יהוה", "אלהי", "אלהים", "אדני", "אל")
_EL_PHRASES = frozenset(
    [
        "שדי",
        "עליון",
        "עולם",
        "ראי",
        "קנא",
        "רחום",
        "חי",
        "נקמות",
        "דעות",
        "גבור",
        "נורא",
        "גדול",
        "אמונה",
    ]
)
_ELOHIM_ENDINGS = ("ים", "י", "יך", "יו", "ינו", "יכם", "יהם", "יהן", "יה", "ימו")


def skeleton(word: str) -> str:
    """The letters of a word without vowels, dots or cantillation."""
    return "".join(_LETTER.findall(word))


def _split(word: str) -> list[tuple[str, str]]:
    """A word as (letter, its marks) pairs."""
    pairs: list[tuple[str, str]] = []
    for char in word:
        if _LETTER.match(char):
            pairs.append((char, ""))
        elif pairs:
            letter, marks = pairs[-1]
            pairs[-1] = (letter, marks + char)
    return pairs


def _join(pairs: list[tuple[str, str]]) -> str:
    return "".join(letter + marks for letter, marks in pairs)


def _prefix_length(letters: str, rest: str) -> int | None:
    """How many prefix letters sit in front of `rest` in `letters`, or None."""
    if not letters.endswith(rest):
        return None
    prefix = letters[: len(letters) - len(rest)]
    if len(prefix) > 3 or any(c not in _PREFIXES for c in prefix):
        return None
    return len(prefix)


def _dash_after(pairs: list[tuple[str, str]], index: int) -> str:
    """The word with a maqaf-like hyphen after the letter at `index` (and its
    vowels); the cantillation stays at the end of the word."""
    head = _join(pairs[: index + 1])
    return head + MAQAF + _join(pairs[index + 1 :])


HATAF_SEGOL = "\u05b1"


def _is_elohim(pairs: list[tuple[str, str]], letters: str) -> int | None:
    """Where the aleph of אלהים (or אלהי…, אלוה) is, or None."""
    # Pointed: אֱלֹהִים, the Aramaic אֱלָהָא of Daniel and Ezra, and אֱלוֹהַּ all
    # start with an aleph that has a hataf-segol
    for at in range(min(4, len(pairs))):
        if (
            pairs[at][0] == "א"
            and HATAF_SEGOL in pairs[at][1]
            and letters[at : at + 3] in ("אלה", "אלו")
            and len(letters) - at <= 6
            and (letters[at : at + 3] == "אלה" or letters[at : at + 4] == "אלוה")
            and all(c in _PREFIXES for c in letters[:at])
        ):
            return at
    for stem in ("אלה", "אלוה"):
        for ending in ("", *_ELOHIM_ENDINGS):
            if stem == "אלה" and not ending:
                continue
            found = _prefix_length(letters, stem + ending)
            if found is not None:
                return found
    return None


def _is_name(letters: str) -> bool:
    """Whether a word's letters are one of the Names, with a prefix letter or two
    (what precedes צבאות when it is itself a Name)."""
    return any(_prefix_length(letters, name) is not None for name in _BEFORE_TSEVAOT)


def _adonai(pairs: list[tuple[str, str]], letters: str) -> int | None:
    at = _prefix_length(letters, "אדני")
    if at is None:
        return None
    nun = pairs[at + 2][1]
    return at + 1 if QAMATS in nun or PATAH in nun else None


def _shaddai(pairs: list[tuple[str, str]], letters: str) -> int | None:
    at = _prefix_length(letters, "שדי")
    if at is None:
        return None
    shin = pairs[at][1]
    if SIN_DOT in shin:
        return None
    return at if SHIN_DOT in shin or PATAH in shin else None


def _kah(pairs: list[tuple[str, str]], letters: str) -> int | None:
    """יָהּ: the he carries a mappiq; only ב can stand in front of it."""
    at = _prefix_length(letters, "יה")
    if at is None or at > 1 or (at == 1 and letters[0] != "ב"):
        return None
    return at if MAPPIQ in pairs[at + 1][1] else None


def _change(word: str, previous: str, following: str) -> str:
    """One Hebrew word as it prints; `previous` and `following` are the
    skeletons of its neighbours ("" if none)."""
    letters = skeleton(word)
    if len(letters) < 2:
        return word
    pairs = _split(word)
    at = _prefix_length(letters, "יהוה")
    if at is not None:
        # keep the prefix letters and their vowels, drop the Name's own
        return _join(pairs[:at]) + "ה" + GERESH
    at = _is_elohim(pairs, letters)
    if at is not None:
        return _dash_after(pairs, at)
    at = _adonai(pairs, letters)
    if at is not None:
        return _dash_after(pairs, at)
    at = _shaddai(pairs, letters)
    if at is not None:
        return _dash_after(pairs, at)
    if letters == "אל" and following in _EL_PHRASES and SEGOL not in pairs[0][1]:
        return _dash_after(pairs, 0)
    if letters in ("צבאות", "הצבאות") and _is_name(previous):
        return _dash_after(pairs, len(letters) - 5)
    at = _kah(pairs, letters)
    if at is not None:
        pairs[at] = ("ק", pairs[at][1])
        return _dash_after(pairs, at)
    return word


def print_safe(text: str) -> str:
    """Hebrew text with the Names changed for print. Everything else (spaces,
    punctuation, verse numbers) is untouched."""
    found = list(_WORD.finditer(text))
    skeletons = [skeleton(m.group()) for m in found]
    out: list[str] = []
    end = 0
    for i, match in enumerate(found):
        out.append(text[end : match.start()])
        previous = skeletons[i - 1] if i else ""
        following = skeletons[i + 1] if i + 1 < len(found) else ""
        # a Name's neighbour counts only if nothing but a space or a maqaf lies
        # between them
        if i and not re.fullmatch(
            r"[ \u05be]+", text[found[i - 1].end() : match.start()]
        ):
            previous = ""
        if i + 1 < len(found) and not re.fullmatch(
            r"[ \u05be]+", text[match.end() : found[i + 1].start()]
        ):
            following = ""
        out.append(_change(match.group(), previous, following))
        end = match.end()
    out.append(text[end:])
    return "".join(out)


_ENGLISH = (
    (re.compile(r"\bLORD\b"), "L-RD"),
    (re.compile(r"\bGOD\b"), "G-D"),
    (re.compile(r"\bLord\b"), "L-rd"),
    (re.compile(r"\bGod\b"), "G-d"),
)


def print_safe_english(text: str) -> str:
    """The same for the English (the JPS translation writes the Name as LORD and
    Elohim as God): L-RD, G-D, L-rd, G-d. Lower-case "lord" and "god" (a man, an
    idol) are left alone."""
    for pattern, replacement in _ENGLISH:
        text = pattern.sub(replacement, text)
    return text
