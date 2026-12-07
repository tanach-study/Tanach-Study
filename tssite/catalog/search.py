"""Search over the classes and the teachers: by title, teacher, description and
topics (the text and references are searched by `tssite.library`)."""

from collections.abc import Iterable
from dataclasses import dataclass

from django.db.models import Q, TextField
from django.db.models.functions import Cast

from tssite.catalog import teachers
from tssite.catalog.catalog import recordings, with_nodes
from tssite.catalog.lessons import Lesson, lesson_of
from tssite.catalog.steps import lesson_label, lesson_path
from tssite.people.api import Teacher

MAX_TOKENS = 6
SNIPPET_LENGTH = 200
NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


def tradition_rank(teacher: Teacher | None) -> int:
    """Sephardic teachers first, then Tanach Study's own (no tradition set),
    then the rest. Python's sort is stable, so the catalog's order holds inside."""
    if teacher is None or teacher.tradition == Teacher.Tradition.UNSPECIFIED:
        return 1
    return 0 if teacher.tradition == Teacher.Tradition.SEPHARDIC else 2


@dataclass(frozen=True)
class ClassHit:
    lesson: Lesson
    label: str
    url: str
    teacher: str
    snippet: str
    topics: tuple[str, ...]


@dataclass(frozen=True)
class TeacherHit:
    name: str
    url: str
    image: str | None
    tradition: str


def _tokens(query: str) -> list[str]:
    words = [word for word in query.split() if len(word) >= 2 or not word.isdigit()]
    return words[:MAX_TOKENS]


def _snippet(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= SNIPPET_LENGTH:
        return text
    return text[:SNIPPET_LENGTH].rsplit(" ", 1)[0] + "…"


def class_hits(query: str, limit: int = 30) -> list[ClassHit]:
    """Classes where every word of the query is in the title (sefer and perek),
    the teacher's name, the description or the topics."""
    words = _tokens(query)
    if not words:
        return []
    queryset = recordings().annotate(
        topics_text=Cast("topics", output_field=TextField())
    )
    for word in words:
        queryset = queryset.filter(
            Q(teacher__fname__icontains=word)
            | Q(teacher__mname__icontains=word)
            | Q(teacher__lname__icontains=word)
            | Q(part__unit__book__title__icontains=word)
            | Q(part__unit__book__name__icontains=word)
            | Q(part__unit__title__icontains=word)
            | Q(part__title__icontains=word)
            | Q(description__icontains=word)
            | Q(topics_text__icontains=word)
        )
    rows = list(with_nodes(queryset)[: limit * 4])
    rows.sort(key=lambda recording: tradition_rank(recording.teacher))
    hits = []
    for recording in rows[:limit]:
        lesson = lesson_of(recording)
        teacher = recording.teacher
        hits.append(
            ClassHit(
                lesson=lesson,
                label=lesson_label(lesson),
                url=lesson_path(lesson),
                teacher=teachers.full_name(teacher) if teacher else "",
                snippet=_snippet(recording.description),
                topics=tuple(str(topic) for topic in recording.topics),
            )
        )
    return hits


def teacher_hits(query: str) -> list[TeacherHit]:
    """Teachers whose name has every word of the query (Sephardic first)."""
    words = [word.casefold() for word in _tokens(query)]
    if not words:
        return []
    found = [
        teacher
        for teacher in teachers.all_teachers()
        if all(word in teachers.list_name(teacher).casefold() for word in words)
    ]
    found.sort(key=tradition_rank)
    return [
        TeacherHit(
            name=teachers.list_name(teacher),
            url=f"/teachers/{teachers.slug_of(teacher)}/",
            image=teacher.image_url,
            tradition=teacher.tradition,
        )
        for teacher in found
    ]


def perek_classes(pairs: Iterable[tuple[str, str]]) -> dict[tuple[str, str], ClassHit]:
    """The first class (Sephardic teachers first) of each (sefer, perek) of Nach
    that has one, for showing under a hit in the text."""
    wanted = set(pairs)
    if not wanted:
        return {}
    queryset = recordings().filter(
        part__unit__book__group__corpus__key__in=NACH,
        part__unit__book__slug__in={sefer for sefer, _ in wanted},
        part__unit__slug__in={perek for _, perek in wanted},
    )
    rows = sorted(
        (r for r in with_nodes(queryset)),
        key=lambda recording: tradition_rank(recording.teacher),
    )
    found: dict[tuple[str, str], ClassHit] = {}
    for recording in rows:
        key = (recording.part.unit.book.slug, recording.part.unit.slug)
        if key not in wanted or key in found:
            continue
        lesson = lesson_of(recording)
        teacher = recording.teacher
        found[key] = ClassHit(
            lesson=lesson,
            label=lesson_label(lesson),
            url=lesson_path(lesson),
            teacher=teachers.full_name(teacher) if teacher else "",
            snippet=_snippet(recording.description),
            topics=tuple(str(topic) for topic in recording.topics),
        )
    return found
