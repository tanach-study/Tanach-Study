"""'What did I learn' (spec 62): a perek's three recap lines and its
flashcards, what the perek page and the review read, and AI drafting of them.

Only published rows are ever returned (C-15). Drafts come from our own
published summary through the drafting provider (D-18) and wait in the admin.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from django.db import transaction

from tssite.content.drafting import DraftingProvider, DraftRequest, source_note
from tssite.content.models import Flashcard, Recap, Status
from tssite.content.prompts import DraftReport, own_summary_text
from tssite.library.api import Unit

RECAP_LINES = 3
CARDS_PER_PEREK = 3


@dataclass(frozen=True)
class CardView:
    id: int
    unit_id: int
    language: str
    front: str
    back: str
    recording_id: int | None
    at_ms: int | None

    @property
    def is_hebrew(self) -> bool:
        return self.language == "he"

    @property
    def at_seconds(self) -> int | None:
        return None if self.at_ms is None else self.at_ms // 1000

    @property
    def at_label(self) -> str:
        """The class time as "12:40", or "" when unknown."""
        if self.at_ms is None:
            return ""
        seconds = self.at_ms // 1000
        return f"{seconds // 60}:{seconds % 60:02d}"


@dataclass(frozen=True)
class RecapView:
    unit_id: int
    language: str
    lines: tuple[str, ...]

    @property
    def is_hebrew(self) -> bool:
        return self.language == "he"


def _lines(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(str(v).strip() for v in value if str(v).strip())[:RECAP_LINES]


def recaps_for_units(unit_ids: Iterable[int]) -> dict[int, list[RecapView]]:
    """Published recaps by unit, English first."""
    found: dict[int, list[RecapView]] = {}
    rows = Recap.objects.filter(unit_id__in=list(unit_ids), status=Status.PUBLISHED)
    for row in sorted(rows, key=lambda r: (r.language != "en", r.language)):
        lines = _lines(row.lines)
        if lines:
            found.setdefault(row.unit_id, []).append(
                RecapView(unit_id=row.unit_id, language=row.language, lines=lines)
            )
    return found


def cards_for_units(unit_ids: Iterable[int]) -> dict[int, list[CardView]]:
    """Published flashcards by unit, in their order."""
    found: dict[int, list[CardView]] = {}
    for row in Flashcard.objects.filter(
        unit_id__in=list(unit_ids), status=Status.PUBLISHED
    ):
        if row.front.strip() and row.back.strip():
            found.setdefault(row.unit_id, []).append(
                CardView(
                    id=row.pk,
                    unit_id=row.unit_id,
                    language=row.language,
                    front=row.front,
                    back=row.back,
                    recording_id=row.recording_id,
                    at_ms=row.at_ms,
                )
            )
    return found


def draft_recap(
    unit: Unit, drafting: DraftingProvider, *, dry_run: bool = False
) -> DraftReport:
    """Ask the provider for three recap lines and three flashcards on a unit,
    from our own published summary. Saved as drafts; an existing recap in the
    same language (draft or published) is left alone."""
    source = own_summary_text(unit.pk)
    if not source:
        return DraftReport(0, "no published summary of our own to draft from")
    title = f"{unit.book.title or unit.book.slug} {unit.slug}"
    note = source_note(drafting, "our published summary")
    created = 0
    recap: Recap | None = None
    if not Recap.objects.filter(unit=unit, language="en").exists():
        lines = drafting.draft(DraftRequest("recap", title, source, count=RECAP_LINES))
        recap = Recap(
            unit=unit,
            language="en",
            lines=[item.text for item in lines][:RECAP_LINES],
            status=Status.DRAFT,
            ai_drafted=True,
            source_note=note,
        )
        created += 1
    cards = [
        Flashcard(
            unit=unit,
            language="en",
            front=item.text,
            back=item.answer,
            status=Status.DRAFT,
            ai_drafted=True,
            source_note=note,
            sort=100 + n,
        )
        for n, item in enumerate(
            drafting.draft(
                DraftRequest("flashcards", title, source, count=CARDS_PER_PEREK)
            )
        )
    ]
    created += len(cards)
    if dry_run:
        return DraftReport(created)
    with transaction.atomic():
        if recap is not None:
            recap.save()
        Flashcard.objects.bulk_create(cards)
    return DraftReport(created)


@dataclass(frozen=True)
class PerekRecap:
    recap: RecapView | None
    cards: tuple[CardView, ...]

    def __bool__(self) -> bool:
        return self.recap is not None or bool(self.cards)


def recap_for_perek(sefer: str, perek: str) -> PerekRecap:
    """A perek's published recap (English first) and flashcards."""
    unit = Unit.objects.filter(book__slug=sefer, slug=perek).first()
    if unit is None:
        return PerekRecap(None, ())
    recaps = recaps_for_units([unit.pk]).get(unit.pk, [])
    return PerekRecap(
        recap=recaps[0] if recaps else None,
        cards=tuple(cards_for_units([unit.pk]).get(unit.pk, [])[:CARDS_PER_PEREK]),
    )
