"""Ask, start to finish: retrieve, write, check, store (spec 52).

`ask()` is what the web page, WhatsApp and the AI connector call. It

1. enforces the per-visitor rate limit (ASK_RATE_LIMIT_PER_HOUR),
2. reuses a recent answer to the same question (ASK_CACHE_DAYS, unflagged),
3. finds passages; with none at ASK_MIN_SCORE or above it is `no_match`, and
   the page offers Ask a teacher,
4. writes the short answer with the model, unless today's spend has reached
   ASK_DAILY_BUDGET_CENTS, in which case it shows only the Listen links,
5. stores the Question and the Answer.

Every outcome carries the classes to listen to, each at its minute.
"""

import datetime
import hashlib
from dataclasses import dataclass, field, replace

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from tssite.ask.answer import LABEL, LABEL_HE, write_answer
from tssite.ask.models import Answer, Question, TranscriptChunk
from tssite.ask.normalize import question_hash
from tssite.ask.providers import AnswerModel, default_model
from tssite.ask.retrieve import Hit, Retriever, default_retriever
from tssite.ask.sefaria import PasukText, pasuk, texts_for
from tssite.catalog.api import Lesson, lesson_label, lesson_path, lessons_by_id
from tssite.content.api import OutsideIndex, OutsidePassage, outside_passages
from tssite.people.api import display_name
from tssite.transcripts.api import published_transcript_recordings

MAX_QUESTION = 500
_HEBREW = range(0x0590, 0x0600)


class AskDisabled(Exception):
    """ASK_ENABLED is off (decisions D-18 and D-24)."""


class RateLimited(Exception):
    """This visitor has asked ASK_RATE_LIMIT_PER_HOUR questions this hour."""


@dataclass(frozen=True)
class Listen:
    recording_id: int
    label: str
    teacher: str
    start_ms: int
    url: str
    quote: str
    # The link opens the class's published transcript at this moment (Track B's
    # #t=&r= link, with the transcript panel) rather than only the recording
    transcript: bool = False

    @property
    def at(self) -> str:
        """ "12:40" or "1:02:05"."""
        seconds = self.start_ms // 1000
        hours, rest = divmod(seconds, 3600)
        minutes, secs = divmod(rest, 60)
        return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


@dataclass(frozen=True)
class AskResult:
    # "answer" (a written summary and Listen links), "listen" (Listen links
    # only: the budget is spent or no sentence passed the check) or "no_match"
    kind: str
    question_id: int
    body: str = ""
    label: str = ""
    listen: list[Listen] = field(default_factory=list)
    verses: list[PasukText] = field(default_factory=list)
    answer_id: int | None = None
    cached: bool = False
    # J19g (spec 80): passages from outside teachers who gave permission (D-10;
    # ASK_OUTSIDE_TEACHERS). Shown as links beside the answer, never given to
    # the model and never mixed into "Listen to the teacher". Empty while no
    # teacher is permitted or nothing is indexed.
    outside: list[OutsidePassage] = field(default_factory=list)


def is_hebrew(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(ord(c) in _HEBREW for c in letters) * 2 >= len(letters)


def clean(text: str) -> str:
    return " ".join(text.split())[:MAX_QUESTION]


# Rate limit -----------------------------------------------------------------


def visitor_key(address: str) -> str:
    """A key for the rate limit that is not the address itself."""
    salted = f"{settings.SECRET_KEY}:{address}".encode()
    return hashlib.sha256(salted).hexdigest()[:32]


def check_rate(key: str, now: datetime.datetime, limit: int | None = None) -> None:
    """Count one question for `key` this hour; RateLimited past the limit.

    Uses Django's cache (per process unless a shared cache is configured, which
    makes the limit a little looser, never tighter)."""
    limit = settings.ASK_RATE_LIMIT_PER_HOUR if limit is None else limit
    bucket = f"ask-rate:{key}:{now:%Y%m%d%H}"
    cache.add(bucket, 0, timeout=3600)
    try:
        count = cache.incr(bucket)
    except ValueError:
        cache.set(bucket, 1, timeout=3600)
        count = 1
    if count > limit:
        raise RateLimited


# Budget ---------------------------------------------------------------------


def spent_today(now: datetime.datetime) -> int:
    """Hundredths of a cent spent on answers since midnight UTC."""
    start = now.astimezone(datetime.UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    total = Answer.objects.filter(created_at__gte=start).aggregate(
        total=Sum("cost_centicents")
    )["total"]
    return int(total or 0)


def within_budget(model: AnswerModel, now: datetime.datetime) -> bool:
    if model.name == "fake":
        return True
    cap = settings.ASK_DAILY_BUDGET_CENTS * 100
    return cap > 0 and spent_today(now) < cap


# Listen links ---------------------------------------------------------------


def _teacher(lesson: Lesson) -> str:
    t = lesson.teacher
    return display_name(t.title, t.fname, t.mname, t.lname) if t else ""


def listen_links(hits: list[Hit], cited: list[int] | None = None) -> list[Listen]:
    """One Listen link per class (its best passage), cited passages first."""
    order = {chunk_id: i for i, chunk_id in enumerate(cited or [])}
    ranked = sorted(hits, key=lambda h: order.get(h.chunk_id, len(order)))
    if cited:
        ranked = [h for h in ranked if h.chunk_id in order] or ranked
    lessons = lessons_by_id(h.recording_id for h in ranked)
    # Integration 02: a class with a published transcript links to that moment
    # in it (seek.js + the transcript panel), once the player is on (C-3)
    with_transcript = (
        published_transcript_recordings([h.recording_id for h in ranked])
        if settings.TRANSCRIPT_PLAYER_ENABLED
        else set()
    )
    out: list[Listen] = []
    seen: set[int] = set()
    for hit in ranked:
        lesson = lessons.get(hit.recording_id)
        if lesson is None or hit.recording_id in seen:
            continue
        seen.add(hit.recording_id)
        seconds = hit.start_ms // 1000
        moment = hit.recording_id in with_transcript
        sep = "#" if moment else "?"
        out.append(
            Listen(
                recording_id=hit.recording_id,
                label=lesson_label(lesson),
                teacher=_teacher(lesson),
                start_ms=hit.start_ms,
                url=f"{lesson_path(lesson)}{sep}t={seconds}&r={hit.recording_id}",
                quote=_quote(hit.text),
                transcript=moment,
            )
        )
    return out


def _quote(text: str, length: int = 220) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else text[:length].rsplit(" ", 1)[0] + "…"


def _verses_for(hits: list[Hit]) -> list[PasukText]:
    lessons = lessons_by_id(h.recording_id for h in hits)
    passages: list[tuple[str, int, str]] = []
    for hit in hits:
        lesson = lessons.get(hit.recording_id)
        if lesson is None or not lesson.unit.isdigit():
            continue
        passages.append((lesson.section, int(lesson.unit), hit.text))
    return texts_for(passages)


def _citations(hits: list[Hit], cited: list[int]) -> list[dict[str, int | str]]:
    by_id = {h.chunk_id: h for h in hits}
    return [
        {
            "chunk_id": by_id[c].chunk_id,
            "recording_id": by_id[c].recording_id,
            "start_ms": by_id[c].start_ms,
            "end_ms": by_id[c].end_ms,
            "quote": _quote(by_id[c].text),
        }
        for c in cited
        if c in by_id
    ]


# The whole thing ------------------------------------------------------------


def _from_cache(question: Question, previous: Answer) -> AskResult:
    answer = Answer.objects.create(
        question=question,
        body=previous.body,
        citations=previous.citations,
        sefaria_refs=previous.sefaria_refs,
        model=f"cache:{previous.pk}",
    )
    hits = [
        Hit(
            chunk_id=int(c["chunk_id"]),
            recording_id=int(c["recording_id"]),
            start_ms=int(c["start_ms"]),
            end_ms=int(c["end_ms"]),
            text=str(c["quote"]),
            score=1.0,
        )
        for c in previous.citations
        if isinstance(c, dict) and "chunk_id" in c
    ]
    verses = [
        v
        for ref in previous.sefaria_refs
        if isinstance(ref, dict)
        and (v := pasuk(str(ref["sefer"]), int(ref["chapter"]), int(ref["verse"])))
    ]
    return AskResult(
        kind="answer" if previous.body else "listen",
        question_id=question.pk,
        body=previous.body,
        label=_label(question.text) if previous.body else "",
        listen=listen_links(hits, [h.chunk_id for h in hits]),
        verses=verses,
        answer_id=answer.pk,
        cached=True,
    )


def _label(question: str) -> str:
    return LABEL_HE if is_hebrew(question) else LABEL


def _recent_answer(digest: str, now: datetime.datetime) -> Answer | None:
    since = now - datetime.timedelta(days=settings.ASK_CACHE_DAYS)
    return (
        Answer.objects.filter(
            question__normalized_hash=digest,
            created_at__gte=since,
            flagged=False,
        )
        .exclude(body="")
        .order_by("-created_at")
        .first()
    )


def ask(
    text: str,
    *,
    channel: str = Question.Channel.WEB,
    user: User | None = None,
    visitor: str | None = None,
    retriever: Retriever | None = None,
    model: AnswerModel | None = None,
    now: datetime.datetime | None = None,
    outside_index: OutsideIndex | None = None,
) -> AskResult:
    """Answer one question. Raises AskDisabled, RateLimited, or ValueError for
    an empty question."""
    if not settings.ASK_ENABLED:
        raise AskDisabled
    now = now or timezone.now()
    text = clean(text)
    if not text:
        raise ValueError("empty question")
    if visitor:
        check_rate(visitor, now)
    digest = question_hash(text)
    question = Question.objects.create(
        user=user, channel=channel, text=text, normalized_hash=digest
    )
    outside = outside_passages(text, outside_index)
    previous = _recent_answer(digest, now)
    if previous is not None:
        question.answer_status = Question.Status.ANSWERED
        question.save(update_fields=["answer_status"])
        return replace(_from_cache(question, previous), outside=outside)

    retriever = retriever or default_retriever()
    hits = retriever.search(text, settings.ASK_MAX_PASSAGES)
    strong = [h for h in hits if h.score >= settings.ASK_MIN_SCORE]
    if not strong:
        return AskResult(kind="no_match", question_id=question.pk, outside=outside)

    verses = _verses_for(strong)
    model = model or default_model()
    body, cited, model_name, cost = "", [], "", 0
    if within_budget(model, now):
        written = write_answer(model, text, strong, verses)
        body, cited, model_name, cost = (
            written.body,
            written.cited,
            written.model,
            written.cost_centicents,
        )
    answer = Answer.objects.create(
        question=question,
        body=body,
        citations=_citations(strong, cited or [h.chunk_id for h in strong]),
        sefaria_refs=[
            {"sefer": v.sefer, "chapter": v.chapter, "verse": v.verse, "ref": v.label}
            for v in verses
        ],
        model=model_name,
        cost_centicents=cost,
    )
    question.answer_status = Question.Status.ANSWERED
    question.save(update_fields=["answer_status"])
    return AskResult(
        kind="answer" if body else "listen",
        question_id=question.pk,
        body=body,
        label=_label(text) if body else "",
        listen=listen_links(strong, cited),
        verses=verses,
        answer_id=answer.pk,
        outside=outside,
    )


def flag_answer(answer_id: int, note: str = "") -> bool:
    """'Report this answer': staff review it, and it is never reused."""
    return bool(
        Answer.objects.filter(pk=answer_id).update(flagged=True, flag_note=note[:1000])
    )


def published_chunk_count() -> int:
    return TranscriptChunk.objects.filter(published=True).count()
