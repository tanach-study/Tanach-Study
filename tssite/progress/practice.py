"""Reading practice (spec 74): score a learner reading a pasuk aloud against the
טעמים recording, with an encouraging score and at most three words to work on.

Off until READING_PRACTICE_ENABLED (decision D-20). Two pieces sit behind
protocols so nothing here calls out on its own:

- `Scorer`: `FakeScorer` (tests), `OwnScorer` (our own: the learner's word
  durations against the reference reading's, aligned with DTW, needs an
  `Aligner`, which is spec 47's forced aligner and not built yet), and
  `RoboRebbeScorer` (a stub until Jesse OKs contacting RoboRebbe, D-20).
- `PracticeAudioStore`: where a recording is kept for 30 days when keeping is on:
  a *private* S3 bucket (O-14, Joey), or nowhere (score, then discard).
"""

import datetime
import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Case, IntegerField, QuerySet, Value, When
from django.utils import timezone

from tssite.library.api import BOOKS, Book, BookInfo, hebrew_verses
from tssite.media.api import TeamimReading
from tssite.progress.practice_models import PendingAudioDeletion, ReadingAttempt

# Feedback never says less than this: a first try should still feel good
SCORE_FLOOR = 55
MAX_WORK_ON = 3
AUDIO_TYPES = ("audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav")


class ScorerUnavailable(RuntimeError):
    """The configured scorer cannot score yet (no aligner, or D-20 not decided)."""


@dataclass(frozen=True)
class WorkOn:
    word: str  # Hebrew with ניקוד and טעמים, shown RTL
    tip: str


@dataclass(frozen=True)
class Score:
    score: int
    good: list[str]
    work_on: list[WorkOn] = field(default_factory=list)

    def headline(self) -> str:
        if self.score >= 90:
            return f"{self.score}: beautiful reading!"
        if self.score >= 80:
            return f"{self.score}: lovely trop!"
        if self.score >= 70:
            return f"{self.score}: good reading, keep going!"
        return f"{self.score}: a great start!"

    def feedback(self) -> dict[str, object]:
        return {
            "headline": self.headline(),
            "good": self.good,
            "work_on": [{"word": w.word, "tip": w.tip} for w in self.work_on],
        }


@dataclass(frozen=True)
class PracticeText:
    """The words being read, with the reference reading's audio (or bytes)."""

    words: list[str]
    reference_audio: bytes | None = None


class Scorer(Protocol):
    provider: str

    def score(self, audio: bytes, text: PracticeText) -> Score: ...


@dataclass
class FakeScorer:
    """Tests: a fixed score; the first words are the ones to work on."""

    value: int = 86
    work_on: int = 3
    provider: str = ReadingAttempt.Provider.FAKE
    calls: list[int] = field(default_factory=list)

    def score(self, audio: bytes, text: PracticeText) -> Score:
        self.calls.append(len(audio))
        return Score(
            score=encouraging(self.value),
            good=["Clear and steady", "Your trop on the long words"],
            work_on=[
                WorkOn(word, "Listen to the reference, then try this word again")
                for word in text.words[: min(self.work_on, MAX_WORK_ON)]
            ],
        )


class Aligner(Protocol):
    """Spec 47's forced aligner: how long each known word took in a recording."""

    def word_durations(self, audio: bytes, words: Sequence[str]) -> list[float]: ...


def dtw(a: Sequence[float], b: Sequence[float]) -> tuple[float, list[tuple[int, int]]]:
    """Dynamic time warping: the cheapest alignment of two sequences (absolute
    difference) and its path of (i, j) pairs."""
    n, m = len(a), len(b)
    if not n or not m:
        return (math.inf if n or m else 0.0), []
    cost = [[math.inf] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            step = abs(a[i - 1] - b[j - 1])
            cost[i][j] = step + min(cost[i - 1][j], cost[i][j - 1], cost[i - 1][j - 1])
    path: list[tuple[int, int]] = []
    i, j = n, m
    while i > 0 and j > 0:
        path.append((i - 1, j - 1))
        moves = {
            (i - 1, j - 1): cost[i - 1][j - 1],
            (i - 1, j): cost[i - 1][j],
            (i, j - 1): cost[i][j - 1],
        }
        i, j = min(moves, key=lambda k: moves[k])
    path.reverse()
    return cost[n][m], path


def _shares(durations: Sequence[float]) -> list[float]:
    total = sum(durations)
    return [d / total for d in durations] if total > 0 else [0.0 for _ in durations]


def encouraging(raw: float) -> int:
    """0–100 with a floor, so a score is always something to build on."""
    return max(SCORE_FLOOR, min(100, round(raw)))


@dataclass
class OwnScorer:
    """Our scorer: each word's share of the reading time, the learner's against
    the reference's, aligned with DTW. Words held much too long or short (where
    the טעמים set the pace) are the ones to work on."""

    aligner: Aligner
    provider: str = ReadingAttempt.Provider.OWN

    def score(self, audio: bytes, text: PracticeText) -> Score:
        if text.reference_audio is None:
            raise ScorerUnavailable("no reference reading for these pesukim")
        mine = _shares(self.aligner.word_durations(audio, text.words))
        theirs = _shares(self.aligner.word_durations(text.reference_audio, text.words))
        _total, path = dtw(mine, theirs)
        if not path:
            raise ScorerUnavailable("nothing to compare")
        off: dict[int, float] = {}
        for i, j in path:
            share = theirs[j] or 1e-6
            off[j] = max(off.get(j, 0.0), abs(mine[i] - theirs[j]) / share)
        mean = sum(off.values()) / len(off)
        raw = 100 * (1 - min(1.0, mean / 1.5))
        worst = sorted((j for j, v in off.items() if v > 0.5), key=lambda j: -off[j])[
            :MAX_WORK_ON
        ]
        good = ["You read every word"] if len(mine) >= len(theirs) else []
        good.append("Your pace on most words matched the reading")
        return Score(
            score=encouraging(raw),
            good=good,
            work_on=[
                WorkOn(
                    text.words[j],
                    "Hold this word a little longer"
                    if mine[min(i for i, jj in path if jj == j)] < theirs[j]
                    else "Move along a little faster here",
                )
                for j in sorted(worst)
            ],
        )


@dataclass
class RoboRebbeScorer:
    """Placeholder for the RoboRebbe pilot (D-20: OK to contact them?). No
    client is written until there is an agreement and an API to write it to."""

    provider: str = ReadingAttempt.Provider.ROBOREBBE

    def score(self, audio: bytes, text: PracticeText) -> Score:
        raise ScorerUnavailable("RoboRebbe is waiting on D-20")


def default_scorer() -> Scorer:
    """PRACTICE_SCORER picks it; "own" needs an aligner (spec 47), not here yet."""
    choice = settings.PRACTICE_SCORER
    if choice == "roborebbe":
        return RoboRebbeScorer()
    raise ScorerUnavailable(
        "our scorer needs the spec 47 aligner, which is not built yet"
    )


class PracticeAudioStore(Protocol):
    def save(self, key: str, data: bytes, content_type: str) -> None: ...

    def delete(self, key: str) -> None: ...


@dataclass
class FakePracticeStore:
    files: dict[str, bytes] = field(default_factory=dict)

    def save(self, key: str, data: bytes, content_type: str) -> None:
        self.files[key] = data

    def delete(self, key: str) -> None:
        self.files.pop(key, None)


class S3PracticeStore:
    """The private practice bucket (O-14): no public access, no CDN, SSE on.
    Joey creates it; the app role needs s3:PutObject and s3:DeleteObject."""

    def __init__(self, bucket: str) -> None:
        import boto3  # only when keeping audio is switched on

        self.bucket = bucket
        self.client = boto3.client("s3")

    def save(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


def default_practice_store() -> PracticeAudioStore | None:
    """None (the default) means a recording is scored and then discarded."""
    bucket = settings.PRACTICE_AUDIO_BUCKET
    return S3PracticeStore(bucket) if bucket else None


@dataclass(frozen=True)
class Reference:
    """A טעמים reading to compare with, Sephardic readers first."""

    id: int
    reader: str
    tradition: str
    url: str


def references(sefer: str, perek: int) -> list[Reference]:
    readings: QuerySet[TeamimReading] = (
        TeamimReading.objects.filter(
            recording__part__unit__book__slug=sefer,
            recording__part__unit__slug=str(perek),
        )
        .exclude(audio="")
        .exclude(audio__isnull=True)
        .select_related("reader")
        .annotate(
            first=Case(
                When(reader__tradition="sephardic", then=Value(0)),
                When(reader__tradition="ashkenazic", then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
        )
        .order_by("first", "id")
    )
    return [
        Reference(
            id=r.pk,
            reader=str(r.reader) if r.reader else "Reader",
            tradition=r.reader.tradition if r.reader else "",
            url=r.audio.url,
        )
        for r in readings
    ]


def practice_book(sefer: str, perek: int) -> tuple[BookInfo, list[str]] | None:
    """The book and its verses (with ניקוד and טעמים), or None."""
    book = next((b for b in BOOKS if b.key == sefer), None)
    if book is None or perek < 1:
        return None
    verses = hebrew_verses(sefer, perek)
    return (book, verses) if verses else None


def words_of(verses: Sequence[str]) -> list[str]:
    """The words, as written (maqaf joins stay; paseq and sof pasuq go)."""
    words: list[str] = []
    for verse in verses:
        for word in verse.replace("׀", " ").replace("׃", " ").split():
            if any("\u05d0" <= ch <= "\u05ea" for ch in word):
                words.append(word)
    return words


def attempts_today(user: User, now: datetime.datetime | None = None) -> int:
    since = (now or timezone.now()) - datetime.timedelta(days=1)
    return ReadingAttempt.objects.filter(user=user, created_at__gte=since).count()


@dataclass(frozen=True)
class AttemptInput:
    user: User
    sefer: str
    perek: int
    verse_start: int
    verse_end: int
    reference: str
    audio: bytes
    content_type: str


def record_attempt(
    given: AttemptInput,
    scorer: Scorer,
    store: PracticeAudioStore | None,
    reference_audio: bytes | None = None,
) -> tuple[ReadingAttempt, Score]:
    """Score a reading and keep the attempt (the audio only if a store is set)."""
    found = practice_book(given.sefer, given.perek)
    if found is None:
        raise ValueError("no such perek")
    _book, verses = found
    if not 1 <= given.verse_start <= given.verse_end <= len(verses):
        raise ValueError("no such pesukim")
    book = Book.objects.filter(slug=given.sefer).first()
    if book is None:
        raise ValueError("no recordings for this book")
    words = words_of(verses[given.verse_start - 1 : given.verse_end])
    result = scorer.score(given.audio, PracticeText(words, reference_audio))
    key = ""
    if store is not None:
        key = f"practice/{given.user.pk}/{uuid.uuid4().hex}"
        store.save(key, given.audio, given.content_type)
    attempt = ReadingAttempt.objects.create(
        user=given.user,
        book=book,
        chapter=given.perek,
        verse_start=given.verse_start,
        verse_end=given.verse_end,
        audio_key=key,
        score=result.score,
        feedback=result.feedback(),
        provider=scorer.provider,
        reference=given.reference
        if given.reference in ReadingAttempt.Reference.values
        else ReadingAttempt.Reference.SEPHARDI,
    )
    return attempt, result


@dataclass
class PruneReport:
    deleted: int = 0
    failed: list[str] = field(default_factory=list)


def prune_practice_audio(
    store: PracticeAudioStore, now: datetime.datetime, days: int = 30
) -> PruneReport:
    """Delete recordings older than `days` and everything queued for deletion
    (accounts deleted); the attempts and their scores stay."""
    report = PruneReport()
    old = ReadingAttempt.objects.exclude(audio_key="").filter(
        created_at__lt=now - datetime.timedelta(days=days)
    )
    for attempt in old:
        try:
            store.delete(attempt.audio_key)
        except Exception:
            report.failed.append(attempt.audio_key)
            continue
        ReadingAttempt.objects.filter(pk=attempt.pk).update(audio_key="")
        report.deleted += 1
    for pending in PendingAudioDeletion.objects.all():
        try:
            store.delete(pending.key)
        except Exception:
            report.failed.append(pending.key)
            continue
        pending.delete()
        report.deleted += 1
    return report
