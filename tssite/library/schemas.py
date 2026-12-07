"""Typed shape of the Hebrew and English text files in `tssite/library/data/`."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

DATA_DIR = Path(__file__).resolve().parent / "data"


class BookText(BaseModel):
    """One book: a list of chapters, each a list of verses (or mishnayot)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hebrew: list[list[str]] = Field(default_factory=list)
    english: list[list[str]] = Field(default_factory=list)


_TEXT = TypeAdapter(dict[str, BookText])


@lru_cache(maxsize=4)
def book_texts(group: str, name: str) -> dict[str, BookText]:
    """tssite/library/data/<group>/<name>.json: every book in the file, by name."""
    return _TEXT.validate_json((DATA_DIR / group / f"{name}.json").read_bytes())


class TeamimBook(BaseModel):
    """One book of the text with טעמים (tanach_teamim/*.json): the Hebrew by
    chapter and verse, the paragraph mark after each verse (petucha, setuma or
    none) and the ketiv/qere pairs by "chapter:verse" (the text has the qere)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hebrew: list[list[str]] = Field(default_factory=list)
    marks: list[list[Literal["petucha", "setuma", "none"]]] = Field(
        default_factory=list
    )
    ketiv_qere: dict[str, list[tuple[str, str]]] = Field(default_factory=dict)
    # A paragraph mark inside a verse, by "chapter:verse": (words before it, kind)
    inner_marks: dict[str, list[tuple[int, Literal["petucha", "setuma"]]]] = Field(
        default_factory=dict
    )


_TEAMIM = TypeAdapter(dict[str, TeamimBook])


@lru_cache(maxsize=5)
def teamim_texts(name: str) -> dict[str, TeamimBook]:
    """tssite/library/data/tanach_teamim/<name>.json: every book in the file."""
    return _TEAMIM.validate_json(
        (DATA_DIR / "tanach_teamim" / f"{name}.json").read_bytes()
    )


class SectionStart(BaseModel):
    """Where a titled section of a perek begins (content, filled in by hand)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    verse: int = Field(ge=1)
    en: str
    he: str = ""


_SECTIONS = TypeAdapter(dict[str, list[SectionStart]])


@lru_cache(maxsize=1)
def section_starts() -> dict[str, list[SectionStart]]:
    """tssite/library/data/sections.json: "<sefer>/<perek>" to its sections."""
    return _SECTIONS.validate_json((DATA_DIR / "sections.json").read_bytes())
