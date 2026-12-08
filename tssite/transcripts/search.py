"""Search inside the classes (GAP-CHECK G2): what the teacher said, with the
moment in the audio.

Every word of the query must be in one line (5 to 15 seconds of speech), in the
form `text.search_form` makes (no vowels, lower case), as a substring, so
"גלית" also finds "וגלית". A word in the alias list (names spelled several
ways, in English and Hebrew: "Goliath" / "גלית") matches any spelling of it.

Only published transcripts are searched, unless the caller asks for machine
drafts too (TRANSCRIPT_SEARCH_DRAFTS_ENABLED, decision C-3); those hits are
marked so the page can say they are unreviewed.
"""

import functools
import json
from dataclasses import dataclass
from pathlib import Path

from django.db.models import Q
from pydantic import TypeAdapter

from tssite.transcripts.models import TranscriptSegment, TranscriptStatus
from tssite.transcripts.text import search_form

MAX_WORDS = 6
MAX_ROWS = 600
ALIASES_FILE = Path(__file__).parent / "data" / "aliases.json"


@dataclass(frozen=True)
class Moment:
    start_ms: int
    text: str
    verse_ref: str


@dataclass(frozen=True)
class TranscriptHit:
    recording_id: int
    reviewed: bool
    moments: tuple[Moment, ...]
    count: int


@functools.cache
def _aliases() -> dict[str, tuple[str, ...]]:
    groups = TypeAdapter(list[list[str]]).validate_python(
        json.loads(ALIASES_FILE.read_text(encoding="utf-8"))
    )
    found: dict[str, tuple[str, ...]] = {}
    for group in groups:
        forms = tuple(dict.fromkeys(f for f in (search_form(g) for g in group) if f))
        for form in forms:
            found[form] = tuple(dict.fromkeys((*found.get(form, ()), *forms)))
    return found


def query_words(query: str) -> list[tuple[str, ...]]:
    """Each word of the query with the other spellings it stands for."""
    aliases = _aliases()
    words = [w for w in search_form(query).split() if len(w) >= 2][:MAX_WORDS]
    return [aliases.get(word, (word,)) for word in words]


def search_transcripts(
    query: str,
    *,
    include_drafts: bool = False,
    max_classes: int = 20,
    per_class: int = 3,
) -> list[TranscriptHit]:
    """The classes whose transcript has a line with every word, most lines
    first, each with its first few moments in order."""
    words = query_words(query)
    if not words:
        return []
    statuses = [TranscriptStatus.PUBLISHED]
    if include_drafts:
        statuses += [TranscriptStatus.MACHINE, TranscriptStatus.IN_REVIEW]
    queryset = TranscriptSegment.objects.filter(transcript__status__in=statuses)
    for forms in words:
        match = Q()
        for form in forms:
            match |= Q(search_text__contains=form)
        queryset = queryset.filter(match)
    rows = queryset.order_by("transcript__recording_id", "index").values_list(
        "transcript__recording_id",
        "transcript__status",
        "start_ms",
        "text",
        "verse_ref",
    )[:MAX_ROWS]
    grouped: dict[int, tuple[str, list[Moment]]] = {}
    for recording_id, status, start_ms, text, verse_ref in rows:
        grouped.setdefault(recording_id, (status, []))[1].append(
            Moment(start_ms=start_ms, text=text, verse_ref=verse_ref)
        )
    hits = [
        TranscriptHit(
            recording_id=recording_id,
            reviewed=status == TranscriptStatus.PUBLISHED,
            moments=tuple(moments[:per_class]),
            count=len(moments),
        )
        for recording_id, (status, moments) in grouped.items()
    ]
    hits.sort(key=lambda hit: (not hit.reviewed, -hit.count, hit.recording_id))
    return hits[:max_classes]
