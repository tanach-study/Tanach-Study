"""Typed shapes of the JSON files in web/data/, parsed once at the boundary.

Every file the site reads is parsed into one of these models, so a malformed
edit fails when the file loads (and in the tests), not on a page. Optional text
fields default to "" rather than None because the templates print them: a
missing key printed as an empty string before, and still does.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

from web.programs import SLUGS, brand

DATA_DIR = Path(__file__).resolve().parent / "data"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- marketing/pages.json ---------------------------------------------------


class TextBlock(_Model):
    type: Literal["text"]
    html: str


class ButtonBlock(_Model):
    type: Literal["button"]
    label: str
    href: str


class RuleBlock(_Model):
    type: Literal["rule"]


class ImageBlock(_Model):
    type: Literal["image"]
    src: str
    alt: str = ""
    caption: str = ""


class VideoBlock(_Model):
    type: Literal["video"]
    id: str
    start: int | None = None


class ProgramButton(_Model):
    label: str
    href: str


class ProgramBlock(_Model):
    type: Literal["program"]
    # The program's slug in web/programs.py (BRAND), for its colours; empty for none.
    program: str = ""
    image: str = ""
    alt: str = ""
    # Draw the brand's primary logo (web/brand.py) in place of an image
    brand_logo: bool = False
    # Draw the site's tagline (web/brand.py) under the logo
    tagline: bool = False
    links: list[str] = Field(default_factory=list)
    button: ProgramButton | None = None

    @model_validator(mode="before")
    @classmethod
    def _program_logo(cls, data: object) -> object:
        """A program block with no image of its own shows its program's lockup."""
        if (
            isinstance(data, dict)
            and data.get("program") in SLUGS
            and not data.get("image")
        ):
            program = brand(data["program"])
            return {
                **data,
                "image": program.logo,
                "alt": data.get("alt") or program.logo_alt,
            }
        return data

    @field_validator("program")
    @classmethod
    def _known_program(cls, value: str) -> str:
        if value and value not in SLUGS:
            raise ValueError(
                f"unknown program {value!r}; expected one of {sorted(SLUGS)}"
            )
        return value


class ColumnsBlock(_Model):
    type: Literal["columns"]
    items: list[str]


class Card(_Model):
    image: str
    html: str
    href: str = ""
    alt: str = ""


class CardsBlock(_Model):
    type: Literal["cards"]
    items: list[Card]


class CollectionBlock(_Model):
    type: Literal["collection"]
    name: str


class GalleryBlock(_Model):
    type: Literal["gallery"]
    images: list[str]


class FormField(_Model):
    label: str
    name: str
    type: str = ""
    required: bool = False
    help: str = ""
    options: list[str] = Field(default_factory=list)


class FormBlock(_Model):
    type: Literal["form"]
    fields: list[FormField]
    button: str
    center: bool = False
    mailto: str = ""


class IframeBlock(_Model):
    type: Literal["iframe"]
    src: str
    height: int


class DonorboxBlock(_Model):
    type: Literal["donorbox"]
    src: str


class SocialBlock(_Model):
    type: Literal["social"]


class TodayBlock(_Model):
    """Today's class and a one-tap start; filled from the database by web/views/today.py."""

    type: Literal["today"]


LandingToday = Literal[
    "tanach", "tehillim", "parasha", "parasha-plus", "daf-yomi", "latest", "none"
]
"""Where a landing's class of the day comes from (web/views/landing.py):

- tanach: today's perakim of the daily Tanach (the home page's Today block)
- tehillim: today's perek when the daily Tanach is in Tehillim
- parasha: today's part of the daily parasha
- parasha-plus: this week's parasha in each Parasha Plus track
- daf-yomi: today's daf of the worldwide Daf Yomi cycle (R. Joseph Salem's reading first)
- latest: the program's newest dated class
- none: no class of the day; the Start button goes to `start`
"""


class LandingBlock(_Model):
    """The head of a program's landing page, the same for all eight programs.

    The program's lockup and accent band (web/programs.py), a one-line
    description, the class to start today with a Start button, and the
    podcast links. A landing whose `today` reads the database makes its page a
    `db_page` (web/urls.py).
    """

    type: Literal["landing"]
    program: str
    tagline: str
    today: LandingToday = "none"
    # Where Start goes when there is no class to start today, and its label
    start: ProgramButton
    apple: str = ""
    spotify: str = ""

    @field_validator("program")
    @classmethod
    def _known_program(cls, value: str) -> str:
        if value not in SLUGS:
            raise ValueError(f"unknown program {value!r}; one of {sorted(SLUGS)}")
        return value

    @property
    def reads_database(self) -> bool:
        return self.today != "none"

    @property
    def logo(self) -> str:
        return brand(self.program).logo

    @property
    def logo_alt(self) -> str:
        return brand(self.program).logo_alt


Block = Annotated[
    TextBlock
    | ButtonBlock
    | RuleBlock
    | ImageBlock
    | VideoBlock
    | ProgramBlock
    | ColumnsBlock
    | CardsBlock
    | CollectionBlock
    | GalleryBlock
    | FormBlock
    | IframeBlock
    | DonorboxBlock
    | SocialBlock
    | TodayBlock
    | LandingBlock,
    Field(discriminator="type"),
]


class MarketingPage(_Model):
    path: str
    title: str
    blocks: list[Block]
    image: str = ""
    collection: str = ""
    summary: str = ""
    # The page's meta and Open Graph description; none when empty
    description: str = ""
    wide: bool = False

    @property
    def reads_database(self) -> bool:
        """Whether a block on the page is filled from the database, so the page
        is cached for minutes (`db_page`), not half an hour."""
        return any(
            isinstance(b, TodayBlock)
            or (isinstance(b, LandingBlock) and b.reads_database)
            for b in self.blocks
        )

    @property
    def landing(self) -> LandingBlock | None:
        return next((b for b in self.blocks if isinstance(b, LandingBlock)), None)


# --- mishna_parts.json, talmud_parts.json -----------------------------------


class PartLink(_Model):
    name: str
    url: str
    active: bool


# --- yerushalmi.json --------------------------------------------------------


class YerushalmiChapter(_Model):
    number: int
    path: str = ""


class YerushalmiBook(_Model):
    name: str
    title: str
    modifier: str = ""
    notes: str = ""
    unavailable: bool = False
    chapters: list[YerushalmiChapter]


class Yerushalmi(_Model):
    torah: list[YerushalmiBook] = Field(default_factory=list)
    neviim: list[YerushalmiBook] = Field(default_factory=list)
    ketuvim: list[YerushalmiBook] = Field(default_factory=list)
    mishna: list[YerushalmiBook] = Field(default_factory=list)


# --- loaders ----------------------------------------------------------------

_MARKETING = TypeAdapter(dict[str, MarketingPage])
_PARTS = TypeAdapter(dict[str, list[PartLink]])


def _read(path: Path) -> bytes:
    return path.read_bytes()


@cache
def marketing_pages() -> dict[str, MarketingPage]:
    return _MARKETING.validate_json(_read(DATA_DIR / "marketing" / "pages.json"))


@cache
def parts_file(
    name: Literal["mishna_parts", "talmud_parts"],
) -> dict[str, list[PartLink]]:
    return _PARTS.validate_json(_read(DATA_DIR / f"{name}.json"))


@cache
def yerushalmi() -> Yerushalmi:
    return Yerushalmi.model_validate_json(_read(DATA_DIR / "yerushalmi.json"))


# --- haftarot.json ----------------------------------------------------------


class HaftaraSource(_Model):
    name: str
    url: str
    package: str
    note: str
    imported_on: str


class ShabbatHaftara(_Model):
    name: str
    ashkenazi: str
    sephardic: str
    chabad: str


class Haftarot(_Model):
    """Each Shabbat's haftara by date, copied from Sefaria (see the source record)."""

    source: HaftaraSource
    first: str
    last: str
    shabbatot: dict[str, ShabbatHaftara]


@cache
def haftarot() -> Haftarot:
    return Haftarot.model_validate_json(_read(DATA_DIR / "haftarot.json"))
