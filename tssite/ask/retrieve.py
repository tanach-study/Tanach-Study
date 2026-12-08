"""Finding the passages of our classes that answer a question.

`Retriever` is the interface. `PythonRetriever` scores passages in Python (used on
SQLite, in tests and for small indexes); `PostgresRetriever` uses PostgreSQL's
full-text search over the `search_vector` column the migration adds. Both
return only published passages (C-3), best first, and when two passages score
the same, Tanach Study's Sephardic teachers come first (spec 52).
"""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from django.db import connection
from django.db.models import Q, QuerySet

from tssite.ask.models import TranscriptChunk
from tssite.ask.normalize import words
from tssite.catalog.api import programs

# How many passages a candidate list may hold before scoring (Python retriever)
CANDIDATES = 2000


@dataclass(frozen=True)
class Hit:
    chunk_id: int
    recording_id: int
    start_ms: int
    end_ms: int
    text: str
    # 0 to 1: the share of the question's words the passage has, weighted by how
    # rare each word is. Ask answers only from passages at or above ASK_MIN_SCORE.
    score: float


class Retriever(Protocol):
    def search(self, question: str, limit: int) -> list[Hit]: ...


def _published() -> QuerySet[TranscriptChunk]:
    return TranscriptChunk.objects.filter(published=True)


def _rank_ties(hits: list[Hit]) -> list[Hit]:
    """Best score first; on a tie, Sephardic teachers, then our own, then the rest."""
    ids = {hit.recording_id for hit in hits}
    chunks = (
        _published()
        .filter(recording_id__in=ids)
        .select_related("recording__teacher")
        .only("recording_id", "recording__teacher__tradition")
    )
    rank = {
        c.recording_id: programs.tradition_rank(c.recording.teacher) for c in chunks
    }
    return sorted(hits, key=lambda h: (-round(h.score, 3), rank.get(h.recording_id, 1)))


type Row = tuple[int, int, int, int, str, str]


def _scored(rows: Sequence[Row], wanted: list[str], limit: int) -> list[Hit]:
    """Score candidate rows (id, recording, start, end, text, search_text): the
    share of the question's words a passage has, each word weighted by how rare
    it is among the candidates."""
    if not rows:
        return []
    seen: Counter[str] = Counter()
    row_words = []
    for row in rows:
        have = set(row[5].split())
        row_words.append(have)
        seen.update(w for w in wanted if w in have)
    total = len(rows)
    weight = {w: math.log(1 + total / (1 + seen[w])) + 0.1 for w in wanted}
    full = sum(weight.values())
    hits = []
    for row, have in zip(rows, row_words, strict=True):
        got = sum(weight[w] for w in wanted if w in have)
        if got:
            hits.append(
                Hit(
                    chunk_id=row[0],
                    recording_id=row[1],
                    start_ms=row[2],
                    end_ms=row[3],
                    text=row[4],
                    score=got / full,
                )
            )
    hits.sort(key=lambda h: -h.score)
    return _rank_ties(hits[: limit * 3])[:limit]


class PythonRetriever:
    """Weighted word overlap. Good enough for tests and a few thousand passages."""

    def search(self, question: str, limit: int) -> list[Hit]:
        wanted = list(dict.fromkeys(words(question)))
        if not wanted:
            return []
        match = Q()
        for word in wanted:
            match |= Q(search_text__contains=word)
        rows: list[Row] = list(
            _published()
            .filter(match)
            .values_list(
                "id", "recording_id", "start_ms", "end_ms", "text", "search_text"
            )[:CANDIDATES]
        )
        return _scored(rows, wanted, limit)


_PG_SEARCH = """
SELECT id, recording_id, start_ms, end_ms, text, search_text
FROM tssite_transcriptchunk
WHERE published AND search_vector @@ to_tsquery('simple', %s)
ORDER BY ts_rank(search_vector, to_tsquery('simple', %s)) DESC
LIMIT %s
"""


class PostgresRetriever:
    """PostgreSQL full-text search (the GIN index) picks the candidates; they are
    scored the same way as the Python retriever's, so ASK_MIN_SCORE means the
    same on both."""

    def search(self, question: str, limit: int) -> list[Hit]:
        wanted = list(dict.fromkeys(words(question)))
        if not wanted:
            return []
        # Any of the words; ts_rank puts the passages with more of them first
        query = " | ".join(w.replace("'", "") for w in wanted)
        with connection.cursor() as cursor:
            cursor.execute(_PG_SEARCH, [query, query, CANDIDATES // 10])
            rows: list[Row] = [
                (int(r[0]), int(r[1]), int(r[2]), int(r[3]), str(r[4]), str(r[5]))
                for r in cursor.fetchall()
            ]
        return _scored(rows, wanted, limit)


def default_retriever() -> Retriever:
    if connection.vendor == "postgresql":
        return PostgresRetriever()
    return PythonRetriever()
