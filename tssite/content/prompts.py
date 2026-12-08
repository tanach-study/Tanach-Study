"""Discussion and שבת-table questions (spec 64): what pages, the Friday email
and the printout read, and AI drafting of new ones.

Only published prompts are ever returned (C-15); drafts wait in the admin for a
person. Family questions keep their short answer, which the page hides behind
"Show answer" and the printout prints upside down.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from django.db import transaction

from tssite.content.drafting import DraftingProvider, DraftRequest, Task, source_note
from tssite.content.models import DiscussionPrompt, Status
from tssite.content.views import is_har_etzion, summaries_for_units
from tssite.library.api import Unit

# On Today, in the Friday email and the printout: a few, not a worksheet
TABLE_QUESTIONS = 4


@dataclass(frozen=True)
class PromptView:
    id: int
    kind: str
    audience: str
    text_en: str
    text_he: str
    answer_en: str
    answer_he: str
    credit: str

    @property
    def is_family(self) -> bool:
        return self.kind == DiscussionPrompt.Kind.SHABBAT_TABLE

    @property
    def is_modern(self) -> bool:
        return self.kind == DiscussionPrompt.Kind.MODERN

    @property
    def has_answer(self) -> bool:
        return bool(self.answer_en or self.answer_he)


def _view(row: DiscussionPrompt) -> PromptView:
    return PromptView(
        id=row.pk,
        kind=row.kind,
        audience=row.audience,
        text_en=row.text_en,
        text_he=row.text_he,
        answer_en=row.answer_en,
        answer_he=row.answer_he,
        credit=row.credit,
    )


@dataclass(frozen=True)
class PerekPrompts:
    discussion: tuple[PromptView, ...]
    family: tuple[PromptView, ...]

    def __bool__(self) -> bool:
        return bool(self.discussion or self.family)


def prompts_for_perek(sefer: str, perek: str) -> PerekPrompts:
    """The published prompts of a perek: further discussion and modern relevance
    (modern last), then the family questions."""
    rows = [
        _view(p)
        for p in DiscussionPrompt.objects.filter(
            status=Status.PUBLISHED, unit__book__slug=sefer, unit__slug=perek
        )
    ]
    discussion = sorted((p for p in rows if not p.is_family), key=lambda p: p.is_modern)
    return PerekPrompts(
        discussion=tuple(discussion),
        family=tuple(p for p in rows if p.is_family),
    )


def table_questions(
    parasha_slugs: Iterable[str] = (),
    unit_ids: Iterable[int] = (),
    limit: int = TABLE_QUESTIONS,
) -> list[PromptView]:
    """Published family questions for the שבת table: the week's parasha first,
    then the week's perakim, at most `limit`."""
    slugs = [s for s in parasha_slugs if s]
    units = list(unit_ids)
    found: list[PromptView] = []
    if slugs:
        found += [
            _view(p)
            for p in DiscussionPrompt.objects.filter(
                status=Status.PUBLISHED,
                kind=DiscussionPrompt.Kind.SHABBAT_TABLE,
                parasha_slug__in=slugs,
            )
        ]
    if units and len(found) < limit:
        found += [
            _view(p)
            for p in DiscussionPrompt.objects.filter(
                status=Status.PUBLISHED,
                kind=DiscussionPrompt.Kind.SHABBAT_TABLE,
                unit_id__in=units,
            )
        ]
    return found[:limit]


def own_summary_text(unit_id: int) -> str:
    """Our own published English summary of a unit, the only text AI drafts are
    made from (not an outside summary we may only excerpt)."""
    views = summaries_for_units([unit_id]).get(unit_id, [])
    for view in views:
        if view.language == "en" and not is_har_etzion(view.source_name):
            return "\n\n".join(view.paragraphs)
    return ""


@dataclass(frozen=True)
class DraftReport:
    created: int
    skipped: str = ""


def draft_prompts(
    unit: Unit,
    drafting: DraftingProvider,
    *,
    family: bool = True,
    count: int = 3,
    dry_run: bool = False,
) -> DraftReport:
    """Ask the provider for discussion questions (and family questions with
    answers) on a unit, from our own published summary. Saved as drafts."""
    source = own_summary_text(unit.pk)
    if not source:
        return DraftReport(0, "no published summary of our own to draft from")
    title = f"{unit.book.title or unit.book.slug} {unit.slug}"
    asks: list[tuple[Task, str]] = [("discussion", DiscussionPrompt.Kind.DISCUSSION)]
    if family:
        asks.append(("shabbat_table", DiscussionPrompt.Kind.SHABBAT_TABLE))
    rows: list[DiscussionPrompt] = []
    for task, kind in asks:
        items = drafting.draft(
            DraftRequest(task=task, title=title, source=source, count=count)
        )
        for sort, item in enumerate(items):
            rows.append(
                DiscussionPrompt(
                    unit=unit,
                    kind=kind,
                    audience=(
                        DiscussionPrompt.Audience.FAMILY
                        if kind == DiscussionPrompt.Kind.SHABBAT_TABLE
                        else DiscussionPrompt.Audience.ADULT
                    ),
                    text_en=item.text,
                    answer_en=item.answer,
                    status=Status.DRAFT,
                    ai_drafted=True,
                    source_note=source_note(drafting, "our published summary"),
                    sort=100 + sort,
                )
            )
    if dry_run:
        return DraftReport(len(rows))
    with transaction.atomic():
        DiscussionPrompt.objects.bulk_create(rows)
    return DraftReport(len(rows))
