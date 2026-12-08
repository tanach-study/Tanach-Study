"""Quizzes on a perek, a sefer or a parasha (J5a, J5b, spec 63).

Short and kind: multiple choice, put the events in order, and who said it.
Some questions are marked modern relevance (J5b). Every answer can point to
the moment in a class that explains it ("Hear it explained: R. X at 12:40").
Map questions wait for spec 44's places, and the importer refuses them.

Only published quizzes are shown (C-15). Who writes the questions (the team,
AI drafts a person reviews, or R. Nathan Dweck's material with his permission)
is decision D-26; `credit` and each question's `author` say whose they are.
Where a question touches a custom, the Sephardic custom is the answer and
`ashkenazi_note` gives the Ashkenazi one.
"""

import csv
import io
import json
import random
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from django.db import transaction
from django.db.models import QuerySet
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from tssite.content.models import Quiz, QuizQuestion, Status
from tssite.library.api import BOOKS, Book, Unit
from tssite.media.api import Recording

KINDS = ("mc", "order", "who_said")
MAX_CHOICES = 8


@dataclass(frozen=True)
class Choice:
    index: int
    text: str


@dataclass(frozen=True)
class QuestionView:
    id: int
    kind: str
    language: str
    prompt: str
    # In the order the page shows them (shuffled once, the same for everyone,
    # for "put in order"); each keeps its index in `choices`
    shown: tuple[Choice, ...]
    answer: tuple[int, ...]
    explanation: str
    ashkenazi_note: str
    modern_relevance: bool
    author: str
    listen_url: str
    listen_label: str

    @property
    def is_hebrew(self) -> bool:
        return self.language == "he"

    @property
    def is_order(self) -> bool:
        return self.kind == QuizQuestion.Kind.ORDER

    def as_json(self) -> dict[str, object]:
        """What quiz.js grades from (the page is the same for everyone)."""
        return {"id": self.id, "kind": self.kind, "answer": list(self.answer)}


@dataclass(frozen=True)
class QuizView:
    id: int
    scope: str
    title: str
    title_he: str
    credit: str
    sefer: str
    perek: str
    parasha_slug: str
    questions: tuple[QuestionView, ...] = field(default=())

    @property
    def url(self) -> str:
        return f"/quizzes/{self.id}/"

    @property
    def perek_url(self) -> str:
        if self.sefer and self.perek:
            return f"/tanach-study/perakim/{self.sefer}/{self.perek}/"
        return ""


def _clock(ms: int) -> str:
    seconds = ms // 1000
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def _shown(question: QuizQuestion, choices: list[str]) -> tuple[Choice, ...]:
    items = [Choice(i, text) for i, text in enumerate(choices)]
    if question.kind == QuizQuestion.Kind.ORDER and len(items) > 1:
        shuffled = items[:]
        random.Random(question.pk).shuffle(shuffled)  # not security
        if shuffled == items:
            shuffled = items[1:] + items[:1]
        return tuple(shuffled)
    return tuple(items)


def _answer(question: QuizQuestion, choices: list[str]) -> tuple[int, ...]:
    if question.kind == QuizQuestion.Kind.ORDER:
        return tuple(range(len(choices)))
    raw = question.answer if isinstance(question.answer, list) else []
    return tuple(int(v) for v in raw if isinstance(v, int))[:1]


def _question_view(question: QuizQuestion) -> QuestionView:
    choices = (
        [str(c) for c in question.choices] if isinstance(question.choices, list) else []
    )
    listen_url = listen_label = ""
    recording = question.recording
    if recording is not None and question.at_ms is not None:
        unit = recording.part.unit
        listen_url = (
            f"/tanach-study/perakim/{unit.book.slug}/{unit.slug}/"
            f"?recording={recording.pk}&at={question.at_ms // 1000}#listen"
        )
        teacher = str(recording.teacher) if recording.teacher else ""
        clock = _clock(question.at_ms)
        listen_label = f"{teacher} at {clock}" if teacher else clock
    return QuestionView(
        id=question.pk,
        kind=question.kind,
        language=question.language,
        prompt=question.prompt,
        shown=_shown(question, choices),
        answer=_answer(question, choices),
        explanation=question.explanation,
        ashkenazi_note=question.ashkenazi_note,
        modern_relevance=question.modern_relevance,
        author=question.author,
        listen_url=listen_url,
        listen_label=listen_label,
    )


def _quiz_view(quiz: Quiz, questions: Iterable[QuizQuestion] = ()) -> QuizView:
    return QuizView(
        id=quiz.pk,
        scope=quiz.scope,
        title=quiz.title,
        title_he=quiz.title_he,
        credit=quiz.credit,
        sefer=quiz.unit.book.slug
        if quiz.unit
        else (quiz.book.slug if quiz.book else ""),
        perek=quiz.unit.slug if quiz.unit else "",
        parasha_slug=quiz.parasha_slug,
        questions=tuple(
            _question_view(q) for q in questions if q.kind != QuizQuestion.Kind.MAP
        ),
    )


def _published() -> QuerySet[Quiz]:
    return Quiz.objects.filter(status=Status.PUBLISHED).select_related(
        "unit__book", "book"
    )


_BOOK_ORDER = {book.key: n for n, book in enumerate(BOOKS)}


@dataclass(frozen=True)
class QuizGroups:
    perakim: tuple[QuizView, ...]
    sefarim: tuple[QuizView, ...]
    parashot: tuple[QuizView, ...]

    def __bool__(self) -> bool:
        return bool(self.perakim or self.sefarim or self.parashot)


def published_quizzes() -> QuizGroups:
    """Every published quiz: perakim and sefarim in Tanach order, then parashot."""
    views = [_quiz_view(q) for q in _published()]

    def tanach_order(view: QuizView) -> tuple[int, int, str]:
        perek = int(view.perek) if view.perek.isdecimal() else 0
        return (_BOOK_ORDER.get(view.sefer, 999), perek, view.title)

    return QuizGroups(
        perakim=tuple(
            sorted((v for v in views if v.scope == "perek"), key=tanach_order)
        ),
        sefarim=tuple(
            sorted((v for v in views if v.scope == "sefer"), key=tanach_order)
        ),
        parashot=tuple(v for v in views if v.scope == "parasha"),
    )


def quiz_view(quiz_id: int) -> QuizView | None:
    """A published quiz with its questions, or None."""
    quiz = _published().filter(pk=quiz_id).first()
    if quiz is None:
        return None
    questions = quiz.questions.select_related(
        "recording__part__unit__book", "recording__teacher"
    )
    return _quiz_view(quiz, questions)


def quiz_for_perek(sefer: str, perek: str) -> QuizView | None:
    """The perek's first published quiz (for a link on the perek page)."""
    quiz = _published().filter(unit__book__slug=sefer, unit__slug=perek).first()
    return _quiz_view(quiz) if quiz is not None else None


def grade(question_id: int, given: list[int]) -> bool | None:
    """Whether `given` answers a question of a published quiz: the chosen
    index, or the indexes in the order the learner put them. None if there is
    no such question."""
    question = (
        QuizQuestion.objects.filter(pk=question_id, quiz__status=Status.PUBLISHED)
        .exclude(kind=QuizQuestion.Kind.MAP)
        .first()
    )
    if question is None:
        return None
    view = _question_view(question)
    return tuple(given) == view.answer and bool(view.answer)


# Importing quizzes (manage.py import_quiz): JSON or CSV, always as drafts


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["mc", "order", "who_said"]
    prompt: str = Field(min_length=3, max_length=2000)
    choices: list[str] = Field(min_length=2, max_length=MAX_CHOICES)
    # The right choice's index (mc, who_said); none for "order" (choices are
    # given in the right order)
    answer: int | None = None
    explanation: str = ""
    ashkenazi_note: str = ""
    language: Literal["en", "he"] = "en"
    recording: int | None = None
    # "12:40" or seconds into the recording
    at: str = ""
    modern_relevance: bool = False
    author: str = ""

    @model_validator(mode="after")
    def _check(self) -> "QuestionIn":
        if any(not c.strip() for c in self.choices):
            raise ValueError("a choice is empty")
        if self.kind == "order":
            if len(self.choices) < 3:
                raise ValueError("put-in-order needs at least 3 events")
            if self.answer is not None:
                raise ValueError(
                    "put-in-order takes no answer: list the events in order"
                )
        elif self.answer is None or not 0 <= self.answer < len(self.choices):
            raise ValueError(
                f"answer must be the index of one of the {len(self.choices)} choices"
            )
        if self.at and parse_at(self.at) is None:
            raise ValueError(f"at {self.at!r} is not m:ss or seconds")
        return self


class QuizIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=256)
    title_he: str = ""
    scope: Literal["perek", "sefer", "parasha"] = "perek"
    sefer: str = ""
    perek: str = ""
    parasha: str = ""
    credit: str = ""
    questions: list[QuestionIn] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _check(self) -> "QuizIn":
        if self.scope == "perek" and not (self.sefer and self.perek):
            raise ValueError("a perek quiz needs sefer and perek")
        if self.scope == "sefer" and not self.sefer:
            raise ValueError("a sefer quiz needs sefer")
        if self.scope == "parasha" and not self.parasha:
            raise ValueError("a parasha quiz needs parasha")
        return self


def parse_at(text: str) -> int | None:
    """ "12:40" or "760" as milliseconds."""
    parts = text.strip().split(":")
    if not all(p.isdecimal() for p in parts) or not 1 <= len(parts) <= 3:
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds * 1000


class QuizImportError(ValueError):
    pass


def _errors(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'quiz'}: {e['msg']}"
        for e in error.errors()
    )


def parse_quizzes(text: str, filename: str = "") -> list[QuizIn]:
    """Quizzes from a JSON file (one quiz or a list) or a CSV file (one row per
    question; rows with the same title make one quiz). Raises QuizImportError
    with every problem found."""
    if filename.endswith(".csv"):
        return _parse_csv(text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise QuizImportError(f"not JSON: {error}") from error
    items = data if isinstance(data, list) else [data]
    found: list[QuizIn] = []
    problems: list[str] = []
    for n, item in enumerate(items, 1):
        try:
            found.append(QuizIn.model_validate(item))
        except ValidationError as error:
            problems.append(f"quiz {n}: {_errors(error)}")
    if problems:
        raise QuizImportError("\n".join(problems))
    return found


CSV_COLUMNS = (
    "title", "scope", "sefer", "perek", "parasha", "credit", "kind", "prompt",
    "choices", "answer", "explanation", "ashkenazi_note", "language",
    "recording", "at", "modern_relevance", "author",
)  # fmt: skip


def _parse_csv(text: str) -> list[QuizIn]:
    reader = csv.DictReader(io.StringIO(text))
    missing = {"title", "kind", "prompt", "choices"} - set(reader.fieldnames or ())
    if missing:
        raise QuizImportError(f"missing columns: {', '.join(sorted(missing))}")
    unknown = set(reader.fieldnames or ()) - set(CSV_COLUMNS)
    if unknown:
        raise QuizImportError(f"unknown columns: {', '.join(sorted(unknown))}")
    quizzes: dict[str, dict[str, object]] = {}
    for row in reader:
        title = (row.get("title") or "").strip()
        quiz = quizzes.setdefault(
            title,
            {
                "title": title,
                "scope": (row.get("scope") or "perek").strip(),
                "sefer": (row.get("sefer") or "").strip(),
                "perek": (row.get("perek") or "").strip(),
                "parasha": (row.get("parasha") or "").strip(),
                "credit": (row.get("credit") or "").strip(),
                "questions": [],
            },
        )
        answer = (row.get("answer") or "").strip()
        recording = (row.get("recording") or "").strip()
        question: dict[str, object] = {
            "kind": (row.get("kind") or "").strip(),
            "prompt": (row.get("prompt") or "").strip(),
            "choices": [c.strip() for c in (row.get("choices") or "").split("|")],
            "answer": int(answer) if answer.isdecimal() else None,
            "explanation": (row.get("explanation") or "").strip(),
            "ashkenazi_note": (row.get("ashkenazi_note") or "").strip(),
            "language": (row.get("language") or "en").strip() or "en",
            "recording": int(recording) if recording.isdecimal() else None,
            "at": (row.get("at") or "").strip(),
            "modern_relevance": (row.get("modern_relevance") or "").strip().lower()
            in ("1", "true", "yes", "y"),
            "author": (row.get("author") or "").strip(),
        }
        questions = quiz["questions"]
        assert isinstance(questions, list)
        questions.append(question)
    return parse_quizzes(json.dumps(list(quizzes.values())))


@dataclass(frozen=True)
class QuizImportReport:
    quizzes: int
    questions: int


def import_quizzes(quizzes: list[QuizIn], *, dry_run: bool = False) -> QuizImportReport:
    """Save parsed quizzes as drafts (a person reviews and publishes them).
    Raises QuizImportError if a sefer, perek or recording is unknown."""
    problems: list[str] = []
    rows: list[tuple[Quiz, list[QuizQuestion]]] = []
    for quiz_in in quizzes:
        book = (
            Book.objects.filter(slug=quiz_in.sefer).first() if quiz_in.sefer else None
        )
        unit = None
        if quiz_in.sefer and book is None:
            problems.append(f"{quiz_in.title}: no sefer {quiz_in.sefer!r}")
        if quiz_in.scope == "perek" and book is not None:
            unit = Unit.objects.filter(book=book, slug=quiz_in.perek).first()
            if unit is None:
                problems.append(
                    f"{quiz_in.title}: no perek {quiz_in.sefer} {quiz_in.perek}"
                )
        quiz = Quiz(
            scope=quiz_in.scope,
            book=book,
            unit=unit,
            parasha_slug=quiz_in.parasha,
            title=quiz_in.title,
            title_he=quiz_in.title_he,
            credit=quiz_in.credit,
            status=Status.DRAFT,
            source_note="Imported with import_quiz; needs a person's review",
        )
        questions: list[QuizQuestion] = []
        for n, q in enumerate(quiz_in.questions):
            questions.append(
                QuizQuestion(
                    kind=q.kind,
                    language=q.language,
                    prompt=q.prompt,
                    choices=q.choices,
                    answer=[q.answer] if q.answer is not None else [],
                    explanation=q.explanation,
                    ashkenazi_note=q.ashkenazi_note,
                    recording_id=q.recording,
                    at_ms=parse_at(q.at) if q.at else None,
                    modern_relevance=q.modern_relevance,
                    author=q.author,
                    sort=n,
                )
            )
        rows.append((quiz, questions))
    _check_recordings([q.recording_id for _, qs in rows for q in qs], problems)
    if problems:
        raise QuizImportError("\n".join(problems))
    count = sum(len(qs) for _, qs in rows)
    if dry_run:
        return QuizImportReport(len(rows), count)
    with transaction.atomic():
        for quiz, questions in rows:
            quiz.save()
            for question in questions:
                question.quiz = quiz
            QuizQuestion.objects.bulk_create(questions)
    return QuizImportReport(len(rows), count)


def _check_recordings(ids: list[int | None], problems: list[str]) -> None:
    wanted = {i for i in ids if i is not None}
    known = set(Recording.objects.filter(pk__in=wanted).values_list("pk", flat=True))
    problems += [f"no recording {i}" for i in sorted(wanted - known)]
