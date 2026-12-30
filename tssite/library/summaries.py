"""Daily perek summaries: what the perek page shows, and the CSV importer.

The summaries are posted each day in the WhatsApp group and written by Yeshivat
Har Etzion, a sister organisation, who gave permission to republish them in full
without a credit line. Pages read only published rows and show the whole text.
"""

import csv
import datetime
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import TextIO
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe

from tssite.library.models import (
    PerekSummary,
    SummaryLanguage,
    SummaryStatus,
    Unit,
)

# Paragraphs shown before "Read more"; the rest are on the page, folded
LEAD_PARAGRAPHS = 2
# A summary's first line is its title when it reads like the group's headings
# ("Yehoshua Chapter 1 | Title", "Shemuel II 7 – Title", "Sefer Ovadia | Title",
# "Yirmiyahu Chapter 12"), is at most this long, and a blank line follows it
TITLE_LENGTH = 160
_HEADING = re.compile(
    r"^[^.!?,]{0,60}?\b\d+(?:\s*[–—-]\s*\d+)?\s*(?:[|–—:-]\s*\S|$)"
    r"|^Sefer\s+\S+\s*\|"
)

_BOLD = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")
_URL = re.compile(r"https?://[^\s<>\"]+")
_ITALIC = re.compile(r"(?<![\w_])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])")


def _paragraphs(text: str) -> list[str]:
    """Paragraphs of a chat message: each non-empty line is one."""
    return [line.strip() for line in text.splitlines() if line.strip()]


def _title(text: str) -> tuple[str, str]:
    """Split off the heading line, if the text has one: (title, the rest)."""
    first, blank, rest = text.strip().partition("\n")
    follows = rest.lstrip(" \t").startswith("\n") and rest.strip()
    first = first.strip()
    if blank and follows and len(first) <= TITLE_LENGTH and _HEADING.match(first):
        return first, rest
    return "", text


def _marks(text: str) -> str:
    """Escape plain text, then turn WhatsApp's *bold* and _italic_ into HTML."""
    html: str = escape(text)
    html = _BOLD.sub(r"<strong>\1</strong>", html)
    return _ITALIC.sub(r"<em>\1</em>", html)


def _host(url: str) -> str:
    """The site a link goes to, as a reader would write it ("sefaria.org")."""
    host = urlsplit(url).hostname or url
    return host.removeprefix("www.")


def _link(url: str, short: bool = False) -> str:
    # A sentence's closing punctuation is not part of the address
    trail = len(url) - len(url.rstrip(".,;:!?)”’\"'"))
    url, rest = (url[:-trail], url[-trail:]) if trail else (url, "")
    href = escape(url)
    text = escape(_host(url)) if short else href
    return (
        f'<a href="{href}" rel="noopener nofollow" target="_blank">{text}</a>'
        f"{escape(rest)}"
    )


def _format(line: str, short_links: bool = False) -> SafeString:
    """One paragraph as HTML: text escaped, *bold* and _italic_, links made links.

    With `short_links` a link reads as its site only ("sefaria.org"), for print,
    where a long address is noise; the address stays the link's target."""
    parts = []
    last = 0
    for match in _URL.finditer(line):
        parts.append(_marks(line[last : match.start()]))
        parts.append(_link(match.group(0), short_links))
        last = match.end()
    parts.append(_marks(line[last:]))
    # Every piece is escaped above; the only markup is the tags added here
    return mark_safe("".join(parts))


@dataclass(frozen=True)
class SummaryView:
    """A published summary as a page draws it."""

    language: str
    direction: str
    title: SafeString | None
    """The heading line ("Yehoshua Chapter 1 | Title"), if the summary has one."""
    lead: list[SafeString]
    """The first paragraphs, always shown."""
    more: list[SafeString]
    """The rest, folded under "Read more"; empty for a short summary."""
    posted_on: datetime.date | None
    source_url: str


def view_of(summary: PerekSummary) -> SummaryView:
    title, body = _title(summary.body)
    paragraphs = [_format(line) for line in _paragraphs(body)]
    shown = LEAD_PARAGRAPHS - 1 if title else LEAD_PARAGRAPHS
    hebrew = summary.language == SummaryLanguage.HEBREW
    return SummaryView(
        language=summary.language,
        direction="rtl" if hebrew else "ltr",
        title=_format(title) if title else None,
        # The title counts as one of the paragraphs shown before the fold
        lead=paragraphs[:shown],
        more=paragraphs[shown:],
        posted_on=summary.posted_on,
        source_url=summary.source_url,
    )


def summaries_for_perek(
    sefer: str, perek: str, corpora: Sequence[str]
) -> list[SummaryView]:
    """The published summaries of a perek, English first."""
    rows = PerekSummary.objects.filter(
        unit__book__group__corpus__key__in=corpora,
        unit__book__slug=sefer,
        unit__slug=perek,
        status=SummaryStatus.PUBLISHED,
    ).order_by("language")
    return [view_of(row) for row in rows]


@dataclass(frozen=True)
class PrintedSummary:
    """A published summary whole, for a printout: no fold, links as their site."""

    language: str
    direction: str
    title: SafeString | None
    paragraphs: list[SafeString]


def printed(summary: PerekSummary) -> PrintedSummary:
    title, body = _title(summary.body)
    hebrew = summary.language == SummaryLanguage.HEBREW
    return PrintedSummary(
        language=summary.language,
        direction="rtl" if hebrew else "ltr",
        title=_format(title, short_links=True) if title else None,
        paragraphs=[_format(line, short_links=True) for line in _paragraphs(body)],
    )


def printed_for_perakim(
    perakim: Sequence[tuple[str, str]], corpora: Sequence[str]
) -> dict[tuple[str, str], list[PrintedSummary]]:
    """The published summaries of each (sefer, perek), English first, in one query.

    A perek with none is left out."""
    if not perakim:
        return {}
    wanted = set(perakim)
    rows = (
        PerekSummary.objects.filter(
            unit__book__group__corpus__key__in=corpora,
            unit__book__slug__in={sefer for sefer, _ in wanted},
            unit__slug__in={perek for _, perek in wanted},
            status=SummaryStatus.PUBLISHED,
        )
        .select_related("unit__book")
        .order_by("language")
    )
    found: dict[tuple[str, str], list[PrintedSummary]] = {}
    for row in rows:
        key = (row.unit.book.slug, row.unit.slug)
        if key in wanted:
            found.setdefault(key, []).append(printed(row))
    return found


def publish(summaries: Iterable[PerekSummary]) -> int:
    """Publish drafts; returns how many changed."""
    now = timezone.now()
    count = 0
    for summary in summaries:
        if summary.status != SummaryStatus.PUBLISHED:
            summary.status = SummaryStatus.PUBLISHED
            summary.published_at = now
            summary.save(update_fields=["status", "published_at", "updated_at"])
            count += 1
    return count


def unpublish(summaries: Iterable[PerekSummary]) -> int:
    """Move published summaries back to draft; returns how many changed."""
    count = 0
    for summary in summaries:
        if summary.status != SummaryStatus.DRAFT:
            summary.status = SummaryStatus.DRAFT
            summary.save(update_fields=["status", "updated_at"])
            count += 1
    return count


# The CSV importer

COLUMNS = ("date", "sefer", "perek", "language", "text", "url")


@dataclass
class ImportReport:
    created: int = 0
    updated: int = 0
    kept_published: int = 0
    problems: list[str] = field(default_factory=list)


def _language(value: str) -> str | None:
    value = value.strip().lower()
    if value in ("", "en", "english"):
        return SummaryLanguage.ENGLISH
    if value in ("he", "hebrew", "עברית"):
        return SummaryLanguage.HEBREW
    return None


def _date(value: str) -> datetime.date | None:
    value = value.strip()
    return datetime.date.fromisoformat(value) if value else None


def import_csv(
    source: TextIO, corpora: Sequence[str], *, publish_rows: bool = False
) -> ImportReport:
    """Read summaries from a CSV with the `COLUMNS` header.

    A row becomes a draft (published with `publish_rows`) for its perek and
    language; it replaces an existing draft but never a published summary. Rows
    whose perek is not in the library, or that cannot be read, are listed in the
    report and skipped. Nothing is written if the header is wrong.
    """
    report = ImportReport()
    reader = csv.DictReader(source)
    missing = [name for name in COLUMNS if name not in (reader.fieldnames or [])]
    if missing:
        report.problems.append(f"missing columns: {', '.join(missing)}")
        return report
    with transaction.atomic():
        for number, row in enumerate(reader, start=2):
            _import_row(row, number, corpora, publish_rows, report)
    return report


def _import_row(
    row: dict[str, str],
    number: int,
    corpora: Sequence[str],
    publish_rows: bool,
    report: ImportReport,
) -> None:
    sefer = (row.get("sefer") or "").strip().lower()
    perek = (row.get("perek") or "").strip()
    text = (row.get("text") or "").strip()
    where = f"line {number} ({sefer} {perek})"
    language = _language(row.get("language") or "")
    if language is None:
        report.problems.append(f"{where}: unknown language {row.get('language')!r}")
        return
    if not text:
        report.problems.append(f"{where}: no text")
        return
    try:
        posted_on = _date(row.get("date") or "")
    except ValueError:
        report.problems.append(f"{where}: date is not YYYY-MM-DD")
        return
    unit = Unit.objects.filter(
        book__group__corpus__key__in=corpora, book__slug=sefer, slug=perek
    ).first()
    if unit is None:
        report.problems.append(f"{where}: no such perek in the library")
        return
    existing = PerekSummary.objects.filter(unit=unit, language=language).first()
    if existing is not None and existing.status == SummaryStatus.PUBLISHED:
        report.kept_published += 1
        return
    summary = existing or PerekSummary(unit=unit, language=language)
    summary.body = text
    summary.posted_on = posted_on
    summary.source_url = (row.get("url") or "").strip()
    if publish_rows:
        summary.status = SummaryStatus.PUBLISHED
        summary.published_at = timezone.now()
    try:
        summary.full_clean()
    except ValidationError as error:
        report.problems.append(f"{where}: {'; '.join(error.messages)}")
        return
    summary.save()
    if existing is None:
        report.created += 1
    else:
        report.updated += 1
