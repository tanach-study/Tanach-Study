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


class BookSource(BaseModel):
    """Where one book of a text file was copied from: Sefaria's title for it and
    the address of its file in Sefaria's export."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sefaria_title: str
    export_url: str


class VersionSource(BaseModel):
    """One Sefaria version used in a text file, as Sefaria's export describes it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version_title: str
    license: str
    version_source: str
    books: dict[str, BookSource]


class FileSource(BaseModel):
    """The record for one text file: the Hebrew and the English it holds."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hebrew: VersionSource
    english: VersionSource


class TextSources(BaseModel):
    """tssite/library/data/tanach/sources.json: where the Tanakh text files came
    from. Written by `manage.py import_sefaria_text`; nothing in the app fetches
    from Sefaria."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    export_repository: str
    export_commit: str
    export_index_generated_at: str
    imported_on: str
    files: dict[str, FileSource]


@lru_cache(maxsize=1)
def tanach_sources() -> TextSources:
    """The record of where the Tanakh text files came from."""
    return TextSources.model_validate_json(
        (DATA_DIR / "tanach" / "sources.json").read_bytes()
    )
