"""Quick insights per perek and the teachers' anthology on the פסוקים (spec 65).

`insights_for` reads published rows only and decides how much of each to show:
our own teachers in full; an outside teacher only as far as their recorded
permission allows (J35b: by default a short excerpt and the link). The result is
the same for every visitor, so the perek page stays cacheable.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from tssite.content.models import Insight, Status
from tssite.people.api import Teacher, display_name, teacher_slug

EXCERPT_SENTENCES = 2
_SENTENCE_END = re.compile(r"(?<=[.!?׃])\s+")


def two_sentences(text: str) -> str:
    """At most two sentences, for an excerpt shown under `link` permission."""
    parts = _SENTENCE_END.split(" ".join(text.split()))
    return " ".join(parts[:EXCERPT_SENTENCES])


@dataclass(frozen=True)
class InsightView:
    id: int
    kind: str
    verse_start: int | None
    verse_end: int | None
    text: str
    is_excerpt: bool
    language: str
    teacher: str
    teacher_url: str
    own: bool
    source_name: str
    source_url: str
    recording_id: int | None
    at_seconds: int | None


@dataclass(frozen=True)
class PerekInsights:
    # The perek's quick bullets (no verses), then the anthology by first verse
    bullets: tuple[InsightView, ...] = ()
    anthology: tuple[InsightView, ...] = ()
    verses: tuple[int, ...] = field(default=())

    def __bool__(self) -> bool:
        return bool(self.bullets or self.anthology)


def _teacher(teacher: Teacher | None) -> tuple[str, str]:
    if teacher is None:
        return "", ""
    name = display_name(teacher.title, teacher.fname, teacher.mname, teacher.lname)
    slug = teacher_slug(teacher.title, teacher.fname, teacher.mname, teacher.lname)
    return name, f"/teachers/{slug}/"


def _view(row: Insight) -> InsightView | None:
    own = row.teacher_id is not None
    if own:
        text, is_excerpt = row.body, False
    elif row.permission == Insight.Permission.NONE:
        return None
    elif row.permission == Insight.Permission.FULL:
        text, is_excerpt = row.body, False
    elif row.permission == Insight.Permission.EXCERPT:
        text, is_excerpt = row.excerpt or two_sentences(row.body), True
    else:  # link: never more than two sentences
        text, is_excerpt = two_sentences(row.excerpt or row.body), True
    if not own and not row.source_url:
        # An outside insight is always shown with its link; with none, not at all
        return None
    name, url = _teacher(row.teacher)
    return InsightView(
        id=row.id,
        kind=row.kind,
        verse_start=row.verse_start,
        verse_end=row.verse_end or row.verse_start,
        text=text,
        is_excerpt=is_excerpt,
        language=row.language,
        teacher=name or row.outside_teacher_name,
        teacher_url=url,
        own=own,
        source_name=row.source_name,
        source_url=row.source_url,
        recording_id=row.recording_id,
        at_seconds=row.at_seconds,
    )


def _order(row: Insight) -> tuple[int, int, int, int]:
    """Tanach Study's teachers first, then Sephardic teachers, then the rest."""
    own = 0 if row.teacher_id is not None else 1
    tradition = row.teacher.tradition if row.teacher else row.outside_tradition
    sephardic = 0 if tradition == "sephardic" else 1
    return (own, sephardic, row.sort, row.id)


def insights_for(sefer: str, perek: str, corpora: Sequence[str]) -> PerekInsights:
    rows = list(
        Insight.objects.filter(
            unit__book__slug=sefer,
            unit__slug=perek,
            unit__book__group__corpus__key__in=list(corpora),
            status=Status.PUBLISHED,
        ).select_related("teacher")
    )
    bullets = [
        v
        for r in sorted((r for r in rows if r.verse_start is None), key=_order)
        if (v := _view(r)) is not None
    ]
    anthology = [
        v
        for r in sorted(
            (r for r in rows if r.verse_start is not None),
            key=lambda r: (r.verse_start or 0, *_order(r)),
        )
        if (v := _view(r)) is not None
    ]
    verses = sorted(
        {
            n
            for v in anthology
            for n in range(v.verse_start or 0, (v.verse_end or v.verse_start or 0) + 1)
            if n
        }
    )
    return PerekInsights(tuple(bullets), tuple(anthology), tuple(verses))
