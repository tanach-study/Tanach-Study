"""Typed shapes of the JSON files in web/data/, parsed once at the boundary.

Every file the site reads is parsed into one of these models, so a malformed
edit fails when the file loads (and in the tests), not on a page. Optional text
fields default to "" rather than None because the templates print them: a
missing key printed as an empty string before, and still does.
"""

from __future__ import annotations

from functools import cache, lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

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
    image: str = ""
    alt: str = ""
    animated: bool = False
    links: list[str] = Field(default_factory=list)
    button: ProgramButton | None = None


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
    | SocialBlock,
    Field(discriminator="type"),
]


class MarketingPage(_Model):
    path: str
    title: str
    blocks: list[Block]
    image: str = ""
    collection: str = ""
    summary: str = ""
    wide: bool = False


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


# --- tanach/*.json, mishna/*.json -------------------------------------------


class BookText(_Model):
    """One book: a list of chapters, each a list of verses (or mishnayot)."""

    hebrew: list[list[str]] = Field(default_factory=list)
    english: list[list[str]] = Field(default_factory=list)


# --- loaders ----------------------------------------------------------------

_MARKETING = TypeAdapter(dict[str, MarketingPage])
_PARTS = TypeAdapter(dict[str, list[PartLink]])
_TEXT = TypeAdapter(dict[str, BookText])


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


@lru_cache(maxsize=4)
def book_texts(group: str, name: str) -> dict[str, BookText]:
    """web/data/<group>/<name>.json: every book in the file, by book name."""
    return _TEXT.validate_json(_read(DATA_DIR / group / f"{name}.json"))
