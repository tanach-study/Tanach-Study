"""The introduction to a sefer, as the pages read it: published only, one
language (English first, Hebrew if that is all there is)."""

from dataclasses import dataclass

from tssite.content.links import NACH, OutsideLink
from tssite.content.models import (
    BookIntro,
    ExternalLink,
    ExternalResource,
    Language,
    Status,
)


@dataclass(frozen=True)
class IntroView:
    sefer: str
    language: str
    summary: str
    paragraphs: tuple[str, ...]
    timeline: tuple[tuple[str, str], ...]
    people: tuple[tuple[str, str], ...]
    map_url: str

    @property
    def direction(self) -> str:
        return "rtl" if self.language == Language.HEBREW else "ltr"


def _rows(text: str) -> tuple[tuple[str, str], ...]:
    """One entry per line, "year or name | what" (a line with no bar is all "what")."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        head, bar, tail = line.partition("|")
        rows.append((head.strip(), tail.strip()) if bar else ("", head.strip()))
    return tuple(rows)


def _paragraphs(text: str) -> tuple[str, ...]:
    blocks = (block.strip() for block in text.replace("\r", "").split("\n\n"))
    return tuple(block for block in blocks if block)


def _view(intro: BookIntro) -> IntroView:
    return IntroView(
        sefer=intro.book.slug,
        language=intro.language,
        summary=intro.summary.strip(),
        paragraphs=_paragraphs(intro.body),
        timeline=_rows(intro.timeline),
        people=_rows(intro.key_people),
        map_url=intro.map_url,
    )


def _has_content(view: IntroView) -> bool:
    return bool(
        view.summary or view.paragraphs or view.timeline or view.people or view.map_url
    )


def intros_by_sefer() -> dict[str, IntroView]:
    """The published intro of every sefer of Nach that has one (English if
    there is one, else Hebrew), in one query."""
    rows = BookIntro.objects.filter(
        status=Status.PUBLISHED, book__group__corpus__key__in=NACH
    ).select_related("book")
    found: dict[str, IntroView] = {}
    for intro in sorted(rows, key=lambda r: (r.language != Language.ENGLISH, r.pk)):
        view = _view(intro)
        if _has_content(view):
            found.setdefault(view.sefer, view)
    return found


def intro_for(sefer: str) -> IntroView | None:
    return intros_by_sefer().get(sefer)


def book_links(sefer: str) -> list[OutsideLink]:
    """Intro shiurim and overviews of a sefer on other sites (published, with a
    synopsis, and never from a resource we may not link to), in the staff's order."""
    links = (
        ExternalLink.objects.filter(
            status=Status.PUBLISHED,
            book__slug=sefer,
            book__group__corpus__key__in=NACH,
        )
        .exclude(synopsis="")
        .exclude(resource__permission=ExternalResource.Permission.NONE)
        .select_related("resource")
    )
    return [
        OutsideLink(
            resource=link.resource.name,
            credit=link.resource.credit,
            title=link.title or link.resource.name,
            url=link.url,
            synopsis=link.synopsis,
        )
        for link in links
    ]
