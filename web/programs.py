"""The study programs: their brand accents, and the themes of the study pages.

`BRAND` is the one mapping from a program to its colour. It follows the brand
guide (docs/design/brand-guide.md, "Programs"): Tanach Study is the master
brand, and each of the eight programs is the same logo in its own accent.

Every program has two colours a page may use:

- `accent`, the brand colour. For the program tile, borders, rules, dots and
  large type (the second word of the name, page headings), never body text.
  Two accents (Talmud, Emunah) are below 4.5:1 with cream text, so they are
  only for those uses.
- `safe`, for normal-size text and for filled controls with cream or white
  text (buttons, the active chip or tab). It must reach 4.5:1 (WCAG AA) against
  cream, card cream and white, both ways. It is the accent where the accent
  does, and otherwise the program's `text` shade: the same hue, darker (in
  OKLCH: Talmud keeps hue 67 and Emunah hue 25), just past 4.5:1 with cream.

`web/static/web/css/programs.css` holds the same values as CSS custom
properties (`--program-<slug>`, `--program-<slug>-safe`) and the
`.program-<slug>` classes that set `--program`, `--program-safe` and
`--program-rgb` for everything inside them. A test keeps the two in step.
"""

from dataclasses import dataclass

CREAM = "#F6EFE0"
CARD_CREAM = "#FBF7EC"
WHITE = "#FFFFFF"
AA = 4.5
"""WCAG AA contrast for normal-size text."""


def _luminance(hex_color: str) -> float:
    """Relative luminance, as WCAG 2 defines it."""
    value = hex_color.lstrip("#")
    channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    """The WCAG 2 contrast ratio of two "#RRGGBB" colours, from 1 to 21."""
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _rgb(hex_color: str) -> str:
    value = hex_color.lstrip("#")
    return ", ".join(str(int(value[i : i + 2], 16)) for i in (0, 2, 4))


@dataclass(frozen=True)
class Program:
    slug: str
    name: str
    """The English name. Its last word ("Study", or "Plus") takes the accent."""
    hebrew: str
    accent: str
    on_dark: str = ""
    """The lighter accent for dark backgrounds (from the logo package's on-dark lockups)."""
    text: str = ""
    """A darker shade of the accent for text and buttons, where the accent is
    below AA with cream; empty where the accent passes."""

    @property
    def lead(self) -> str:
        """The name without its last word: "Mishna" of "Mishna Study"."""
        return self.name.rpartition(" ")[0]

    @property
    def accent_word(self) -> str:
        """The name's last word, the one set in the accent."""
        return self.name.rpartition(" ")[2]

    @property
    def safe(self) -> str:
        """The colour for normal-size text and filled controls."""
        return self.text or self.accent

    @property
    def logo(self) -> str:
        """The CDN path of the program's horizontal lockup, for light backgrounds.

        From the logo package (divisions/), uploaded unchanged under
        assets/brand/v1/ (v1 is the package's version).
        Tanach Study is the master brand, so its lockup has no endorsement line.
        """
        folder = self.slug.replace("-", "")
        layout = "horizontal" if self.slug == "tanach" else "horizontal-endorsed"
        return (
            f"assets/brand/v1/divisions/{folder}/{folder}_{layout}_color-on-light.svg"
        )

    @property
    def logo_alt(self) -> str:
        if self.slug == "tanach":
            return f"{self.name}, {self.hebrew}"
        return f"{self.name}, {self.hebrew}, a Tanach Study program"

    @property
    def rgb(self) -> str:
        """The accent as "r, g, b", for rgba() tints."""
        return _rgb(self.accent)


# In the brand guide's order.
BRAND: tuple[Program, ...] = (
    Program("tanach", "Tanach Study", "תנ״ך", "#00748D", on_dark="#3FC3E0"),
    Program("sefer", "Sefer Study", "ספר", "#2E6DB4", on_dark="#6BA3E3"),
    Program("parasha", "Parasha Study", "פרשה", "#2E6B4F", on_dark="#6FBF98"),
    Program("parasha-plus", "Parasha Plus", "פרשה פלוס", "#2E6B4F", on_dark="#6FBF98"),
    Program("mishna", "Mishna Study", "משנה", "#A4343A", on_dark="#E0777D"),
    Program(
        "talmud", "Talmud Study", "תלמוד", "#B8741A", on_dark="#E3A24F", text="#995E07"
    ),
    Program("tehillim", "Tehillim Study", "תהילים", "#6B3A8C", on_dark="#B58AD6"),
    Program(
        "emunah", "Emunah Study", "אמונה", "#C9554F", on_dark="#F08C86", text="#B84541"
    ),
)
_BY_SLUG = {program.slug: program for program in BRAND}
SLUGS = frozenset(_BY_SLUG)


def brand(slug: str) -> Program:
    """The program with this slug; KeyError for any other."""
    return _BY_SLUG[slug]


# The themes of the study pages. `slug` names the program in BRAND whose
# colours the page takes; the classes (in site.css) colour Materialize's
# buttons, tabs and lists.
PROGRAMS: dict[str, dict[str, str]] = {
    "tanachstudy": {
        "slug": "tanach",
        "background_class": "tsblue",
        "text_class": "tsblue-text",
    },
    "mishnastudy": {
        "slug": "mishna",
        "background_class": "msred",
        "text_class": "msred-text",
    },
    "parashastudy": {
        "slug": "parasha",
        "background_class": "psgreen",
        "text_class": "psgreen-text",
    },
    "parashastudyplus": {
        "slug": "parasha-plus",
        "background_class": "psplusgreen",
        "text_class": "psplusgreen-text",
    },
    "talmudstudy": {
        "slug": "talmud",
        "background_class": "talmudgold",
        "text_class": "talmudgold-text",
    },
}

DEFAULT_PROGRAM = "tanachstudy"


def get_program(key: str = DEFAULT_PROGRAM) -> dict[str, str]:
    """A study page's theme, with its program's colours from BRAND."""
    theme = dict(PROGRAMS[key])
    program = brand(theme["slug"])
    theme["key"] = key
    theme["name"] = program.name
    theme["accent"] = program.accent
    theme["safe"] = program.safe
    theme["main_rgb"] = program.rgb
    return theme
