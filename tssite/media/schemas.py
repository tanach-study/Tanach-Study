"""Typed shape of `tssite/media/data/known_broken.json`: the audio addresses the
library audit (December 2026) found returning 404, so they can be marked before
the first `check_media` crawl."""

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, TypeAdapter

DATA_DIR = Path(__file__).resolve().parent / "data"
KNOWN_BROKEN_FILE = DATA_DIR / "known_broken.json"


class KnownBroken(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str
    # Where it was found, for a human reading the file (not used to match).
    program: str
    kind: str
    teacher: str = ""
    where: str = ""


_ENTRIES = TypeAdapter(list[KnownBroken])


@lru_cache(maxsize=1)
def known_broken() -> tuple[KnownBroken, ...]:
    return tuple(_ENTRIES.validate_json(KNOWN_BROKEN_FILE.read_bytes()))
