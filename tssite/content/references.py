"""'This pasuk is discussed in …' (spec 80, J27d). Rows come from staff running
`import_pasuk_references` (Sefaria's links, link only) and are shown only once
published. The perek page reads published rows, the same for every visitor."""

from collections.abc import Sequence
from dataclasses import dataclass

from tssite.content.models import PasukReference, Status
from tssite.library.api import Unit, dicta


@dataclass(frozen=True)
class ReferenceView:
    verse: int
    verse_end: int | None
    collection: str
    title: str
    url: str
    author: str


def references_for(
    sefer: str, perek: str, corpora: Sequence[str]
) -> list[ReferenceView]:
    return [
        ReferenceView(
            verse=row.verse,
            verse_end=row.verse_end,
            collection=row.collection,
            title=row.source_title,
            url=row.source_url,
            author=row.author,
        )
        for row in PasukReference.objects.filter(
            unit__book__slug=sefer,
            unit__slug=perek,
            unit__book__group__corpus__key__in=list(corpora),
            status=Status.PUBLISHED,
        )
    ]


def import_references(
    unit: Unit,
    sefer: str,
    chapter: int,
    collection: str,
    source: dict[str, str],
    links: dicta.WorkLinkSource,
    publish: bool = False,
) -> int:
    """Add the collection's links to one perek; returns how many are new.
    `source` gives the author and a short note for the rows."""
    added = 0
    for link in links.work_links(sefer, chapter, collection):
        _, created = PasukReference.objects.get_or_create(
            unit=unit,
            verse=link.verse,
            source_url=link.url,
            defaults={
                "verse_end": link.verse_end,
                "collection": collection,
                "source_title": link.title[:300],
                "author": source.get("author", ""),
                "note": source.get("note", ""),
                "provider": "sefaria",
                "status": Status.PUBLISHED if publish else Status.DRAFT,
            },
        )
        added += int(created)
    return added
