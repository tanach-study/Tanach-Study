"""Typed shape of the Hebrew and English text files in `tssite/library/data/`."""

from functools import lru_cache
from pathlib import Path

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
