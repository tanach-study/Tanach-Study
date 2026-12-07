"""What the pages and emails read of staff-written content: published only.

A draft never reaches a page, an email or the WhatsApp copy. Summaries from
Yeshivat Har Etzion's שניים ליום are shown in full only when permission has
been given (`settings.SHNAYIM_FULL_TEXT`, decision D-7, off by default);
until then a one-line excerpt and the link are shown, unless Tanach Study has
a summary of its own.
"""

import datetime
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from django.conf import settings

from tssite.content.models import DailyPost, Language, PerekSummary, Status

HAR_ETZION = "שניים ליום, Yeshivat Har Etzion"
HAR_ETZION_URL = "https://www.etzion.org.il"
OWN_SOURCE = "Tanach Study"
EXCERPT_CHARS = 200
_HEBREW = re.compile(r"[\u0590-\u05ff]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s")


def is_har_etzion(source_name: str) -> bool:
    return "har etzion" in source_name.lower()


def paragraphs(text: str) -> list[str]:
    """Blank-line separated paragraphs."""
    return [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]


def excerpt(text: str) -> str:
    """The first sentence, at most EXCERPT_CHARS characters."""
    first = _SENTENCE_END.split(text.strip(), maxsplit=1)[0].strip()
    if len(first) <= EXCERPT_CHARS:
        return first
    return first[: EXCERPT_CHARS - 1].rsplit(" ", 1)[0] + "…"


@dataclass(frozen=True)
class SummaryView:
    unit_id: int
    language: str
    paragraphs: tuple[str, ...]
    source_name: str
    source_url: str
    credit: str
    is_excerpt: bool

    @property
    def direction(self) -> str:
        return "rtl" if self.language == Language.HEBREW else "ltr"

    @property
    def credit_line(self) -> str:
        """ "From שניים ליום, Yeshivat Har Etzion" (or the custom credit)."""
        return self.credit or f"From {self.source_name}"


def _view(row: PerekSummary, own_exists: bool) -> SummaryView | None:
    excerpt_only = is_har_etzion(row.source_name) and not settings.SHNAYIM_FULL_TEXT
    if excerpt_only and own_exists:
        return None  # our own summary is shown instead
    body = paragraphs(row.body)
    if excerpt_only:
        body = [excerpt(row.body)] if row.body.strip() else []
    return SummaryView(
        unit_id=row.unit_id,
        language=row.language,
        paragraphs=tuple(body),
        source_name=row.source_name,
        source_url=row.source_url
        or (HAR_ETZION_URL if is_har_etzion(row.source_name) else ""),
        credit=row.credit,
        is_excerpt=excerpt_only,
    )


def _views(rows: Iterable[PerekSummary]) -> list[SummaryView]:
    ordered = sorted(
        rows,
        key=lambda r: (r.language != Language.ENGLISH, is_har_etzion(r.source_name)),
    )
    own = {(r.unit_id, r.language) for r in ordered if not is_har_etzion(r.source_name)}
    views = [_view(r, (r.unit_id, r.language) in own) for r in ordered]
    return [v for v in views if v is not None]


def summaries_for_units(unit_ids: Iterable[int]) -> dict[int, list[SummaryView]]:
    """The published summaries of these units (English first), by unit id."""
    rows = PerekSummary.objects.filter(
        unit_id__in=list(unit_ids), status=Status.PUBLISHED
    )
    found: dict[int, list[SummaryView]] = {}
    for view in _views(rows):
        found.setdefault(view.unit_id, []).append(view)
    return found


def summaries_for_perek(sefer: str, perek: str) -> list[SummaryView]:
    """The published summaries of a perek of Tanach, by its address."""
    rows = PerekSummary.objects.filter(
        unit__book__slug=sefer, unit__slug=perek, status=Status.PUBLISHED
    )
    return _views(rows)


@dataclass(frozen=True)
class PostView:
    day: datetime.date
    title: str
    body_en: tuple[str, ...]
    body_he: tuple[str, ...]


def post_for(schedule_id: uuid.UUID | str, day: datetime.date) -> PostView | None:
    """The published post of a schedule's local day, or None."""
    post = DailyPost.objects.filter(
        schedule_id=schedule_id, day=day, status=Status.PUBLISHED
    ).first()
    if post is None:
        return None
    return PostView(
        day=post.day,
        title=post.title,
        body_en=tuple(paragraphs(post.body_en)),
        body_he=tuple(paragraphs(post.body_he)),
    )
