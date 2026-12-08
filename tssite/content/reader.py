"""The weekly Shabbat reader's content side (spec 68): its writers, the week's
pieces, and what of each piece may go in an email (J35b).

Pieces come from a source's RSS or Atom feed (`collect_week`, through a
`FeedFetcher`; the real one runs only when READER_FETCH_ENABLED is on) or are
entered by hand in admin. Either way the excerpt is cut to two sentences unless
the source is marked `full`, and our synopsis is written or checked by a person
before staff approve the week.
"""

import datetime
import email.utils
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from django.conf import settings
from django.db.models import Case, IntegerField, QuerySet, Value, When
from django.utils import timezone

from tssite.content.insights import two_sentences
from tssite.content.models import ReaderItem, ReaderSource, ReaderWeek, Status

TOPICS: tuple[tuple[str, str], ...] = (
    ("parasha", "The parasha"),
    ("haftara", "The haftara"),
    ("machshava", "Ideas and thought"),
    ("halacha", "Halacha"),
    ("family", "For the Shabbat table"),
)
TOPIC_KEYS = frozenset(key for key, _ in TOPICS)


def sephardic_first(sources: QuerySet[ReaderSource]) -> QuerySet[ReaderSource]:
    """Sephardic writers first, then by sort and name (spec 68)."""
    return sources.annotate(
        _tradition=Case(
            When(tradition=ReaderSource.Tradition.SEPHARDIC, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        )
    ).order_by("_tradition", "sort", "name")


def published_sources() -> QuerySet[ReaderSource]:
    return sephardic_first(ReaderSource.objects.filter(status=Status.PUBLISHED))


def allowed_excerpt(source: ReaderSource, text: str) -> str:
    """What of a piece's own words may be shown: two sentences, unless the
    author gave permission for the full piece."""
    clean = " ".join(_TAGS.sub(" ", html.unescape(text)).split())
    if source.permission == ReaderSource.Permission.FULL:
        return clean
    return two_sentences(clean)


@dataclass(frozen=True)
class Piece:
    """One piece as the email shows it."""

    title: str
    url: str
    source: str
    language: str
    excerpt: str
    synopsis: str
    # Only for sources that gave permission for the full piece
    pdf_url: str


def piece(item: ReaderItem) -> Piece:
    source = item.source
    full = source.permission == ReaderSource.Permission.FULL
    return Piece(
        title=item.title,
        url=item.url,
        source=source.hebrew_name
        if item.language == ReaderSource.Language.HEBREW and source.hebrew_name
        else source.name,
        language=item.language,
        excerpt=allowed_excerpt(source, item.excerpt),
        synopsis=item.synopsis,
        pdf_url=item.pdf_url if full else "",
    )


def week_ready(week: ReaderWeek) -> list[str]:
    """Why a week can't be approved yet: pieces without our synopsis."""
    return [
        f"“{item.title}” has no synopsis"
        for item in week.items.all()
        if not item.synopsis.strip()
    ]


def approved_pieces(
    shabbat: datetime.date,
    source_ids: Iterable[int],
    topics: Sequence[str],
    languages: Sequence[str],
) -> list[Piece]:
    """The pieces of an approved week from the chosen writers, topics and
    languages, Sephardic writers first. Nothing at all before staff approve the
    week, and nothing added after they did."""
    week = ReaderWeek.objects.filter(shabbat=shabbat, approved_at__isnull=False).first()
    if week is None:
        return []
    assert week.approved_at is not None
    items = (
        ReaderItem.objects.filter(
            week=week,
            source_id__in=list(source_ids),
            source__status=Status.PUBLISHED,
            language__in=list(languages),
            created_at__lte=week.approved_at,
        )
        .select_related("source")
        .annotate(
            _tradition=Case(
                When(source__tradition=ReaderSource.Tradition.SEPHARDIC, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        .order_by("_tradition", "source__sort", "source__name", "id")
    )
    chosen = set(topics)
    out: list[Piece] = []
    for item in items:
        item_topics = set(item.topics or item.source.topics or [])
        if chosen and item_topics and not chosen & item_topics:
            continue
        out.append(piece(item))
    return out


# Feeds


class FeedFetcher(Protocol):
    def fetch(self, url: str) -> bytes: ...


class FakeFetcher:
    """Feeds given in a test, by URL."""

    def __init__(self, feeds: dict[str, bytes]) -> None:
        self.feeds = feeds
        self.urls: list[str] = []

    def fetch(self, url: str) -> bytes:
        self.urls.append(url)
        return self.feeds[url]


class UrlFetcher:
    """Reads a feed over the web; only used when READER_FETCH_ENABLED is on."""

    def fetch(self, url: str) -> bytes:
        if not url.startswith("https://"):
            raise ValueError("feeds must be https")
        request = urllib.request.Request(
            url, headers={"User-Agent": "TanachStudy-ShabbatReader/1.0"}
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            data: bytes = response.read(2_000_000)
            return data


def default_fetcher() -> FeedFetcher | None:
    return UrlFetcher() if settings.READER_FETCH_ENABLED else None


@dataclass(frozen=True)
class FeedEntry:
    title: str
    url: str
    guid: str
    published: datetime.datetime | None
    summary: str


_TAGS = re.compile(r"<[^>]+>")
_ATOM = "{http://www.w3.org/2005/Atom}"


def _text(node: ET.Element | None) -> str:
    return (node.text or "").strip() if node is not None else ""


def _when(value: str) -> datetime.datetime | None:
    if not value:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.UTC)
    return parsed


def parse_feed(data: bytes) -> list[FeedEntry]:
    """Entries of an RSS 2.0 or Atom feed. Refuses feeds that declare a DTD or
    entities (the stdlib parser is not hardened against them)."""
    head = data[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in data.upper():
        raise ValueError("feeds with a DTD or entities are refused")
    root = ET.fromstring(data)
    entries: list[FeedEntry] = []
    for item in root.iter("item"):
        link = _text(item.find("link"))
        entries.append(
            FeedEntry(
                title=_text(item.find("title")),
                url=link,
                guid=_text(item.find("guid")) or link,
                published=_when(_text(item.find("pubDate"))),
                summary=_text(item.find("description")),
            )
        )
    for entry in root.iter(f"{_ATOM}entry"):
        node = entry.find(f"{_ATOM}link")
        link = node.get("href", "") if node is not None else ""
        entries.append(
            FeedEntry(
                title=_text(entry.find(f"{_ATOM}title")),
                url=link,
                guid=_text(entry.find(f"{_ATOM}id")) or link,
                published=_when(
                    _text(entry.find(f"{_ATOM}published"))
                    or _text(entry.find(f"{_ATOM}updated"))
                ),
                summary=_text(entry.find(f"{_ATOM}summary")),
            )
        )
    return [e for e in entries if e.title and e.url.startswith(("https://", "http://"))]


def week_of(shabbat: datetime.date) -> ReaderWeek:
    week, _ = ReaderWeek.objects.get_or_create(shabbat=shabbat)
    return week


def collect_week(
    shabbat: datetime.date, fetcher: FeedFetcher, sources: Iterable[ReaderSource]
) -> dict[str, int]:
    """Add each source's pieces published in the week before `shabbat` (Sunday to
    Friday) to that week's reader. Returns pieces added per source key."""
    week = week_of(shabbat)
    start = shabbat - datetime.timedelta(days=6)
    added: dict[str, int] = {}
    for source in sources:
        if not source.feed_url:
            continue
        count = 0
        for entry in parse_feed(fetcher.fetch(source.feed_url)):
            if entry.published is None:
                continue
            day = timezone.localtime(entry.published).date()
            if not start <= day <= shabbat:
                continue
            _, created = ReaderItem.objects.get_or_create(
                week=week,
                source=source,
                url=entry.url,
                defaults={
                    "title": entry.title[:300],
                    "language": ReaderSource.Language.HEBREW
                    if source.language == ReaderSource.Language.HEBREW
                    else ReaderSource.Language.ENGLISH,
                    "topics": list(source.topics or []),
                    "excerpt": allowed_excerpt(source, entry.summary),
                    "guid": entry.guid[:512],
                },
            )
            count += int(created)
        added[source.key] = count
    return added
