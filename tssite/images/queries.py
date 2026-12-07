"""What the site shows: the pictures for a perek, and the credits list.

Public pages call these with `preview=False`, which returns only pictures that
a person approved (and, if sensitive, a reviewer cleared) and whose use is
confirmed. The staff preview (`preview=True`) also returns pending ones, with
their review state, so a reviewer can see the page as it will look; it is only
ever called from a staff-only route.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from django.db.models import Q, QuerySet

from tssite.images.credit import CreditLine, credit_line, safe_url
from tssite.images.models import TANACH_CORPORA, Image, ImageUse
from tssite.images.sketchfab import embed_url, model_id
from tssite.images.storage import image_url


def public_images() -> QuerySet[Image]:
    """Pictures that may be shown to everyone."""
    return Image.objects.filter(review_status=Image.ReviewStatus.APPROVED).filter(
        Q(sensitive=False) | Q(reviewed_by__isnull=False, reviewed_at__isnull=False)
    )


def verse_label(chapter: int, spans: Sequence[tuple[int, int]]) -> str:
    """ "6:11", "6:11\u201313", or "6:11, 37" for a picture's passages."""
    parts = [
        str(start) if start == end else f"{start}\u2013{end}"
        for start, end in sorted(set(spans))
    ]
    return f"{chapter}:{', '.join(parts)}"


@dataclass(frozen=True)
class PerekImage:
    """One picture on a perek page, ready for the template."""

    id: int
    url: str
    thumb_url: str
    width: int
    height: int
    thumb_width: int
    thumb_height: int
    alt: str
    title_en: str
    title_he: str
    caption_en: str
    caption_he: str
    word: str
    why: str
    verses: str
    first_verse: int
    verse_numbers: tuple[int, ...]
    kind: str
    kind_label: str
    credit: CreditLine
    # Staff preview only; blank on the public page
    review_status: str
    review_status_label: str
    sensitive: bool
    flag_type: str
    flag_note: str
    # A 3D model (spec 45): its Sketchfab id and viewer address, "" for a picture. The
    # poster is `thumb_url`; `url` is the model's page. Nothing loads from Sketchfab
    # until the visitor taps the poster.
    model_id: str = ""
    embed_url: str = ""


def _alt(caption: str, title: str, kind_label: str, verses: str) -> str:
    return caption or title or f"{kind_label} for {verses}"


def images_for_perek(
    book_slug: str,
    chapter: int,
    *,
    corpora: Sequence[str] = TANACH_CORPORA,
    preview: bool = False,
    three_d: bool = False,
) -> list[PerekImage]:
    """The pictures of a perek. 3D models show only with `three_d` (THREE_D_ENABLED)."""
    uses = ImageUse.objects.filter(
        book__slug=book_slug, book__group__corpus__key__in=corpora, chapter=chapter
    ).select_related("image")
    if preview:
        uses = uses.exclude(status=ImageUse.Status.REJECTED).exclude(
            image__review_status=Image.ReviewStatus.REJECTED
        )
    else:
        uses = uses.filter(status=ImageUse.Status.CONFIRMED, image__in=public_images())
    # A picture shows once per perek, at its first passage, with every passage
    # it illustrates listed in the label. Real photos come before AI images.
    by_image: dict[int, list[ImageUse]] = {}
    for use in uses:
        by_image.setdefault(use.image_id, []).append(use)
    ordered = sorted(
        by_image.values(),
        key=lambda group: (
            group[0].image.kind == Image.Kind.AI,
            min(use.sort for use in group),
            min(use.verse_start for use in group),
            group[0].image_id,
        ),
    )
    result: list[PerekImage] = []
    for group in ordered:
        group.sort(key=lambda use: (use.sort, use.verse_start, use.id))
        first = group[0]
        image = first.image
        uid = model_id(image)
        if image.kind == Image.Kind.STILL_3D.value and not (uid and three_d):
            continue
        verses = verse_label(chapter, [(u.verse_start, u.verse_end) for u in group])
        kind_label = Image.Kind(image.kind).label
        thumb_key = image.thumb_cdn_key or ("" if uid else image.cdn_key)
        has_thumb = bool(image.thumb_cdn_key and image.thumb_width)
        result.append(
            PerekImage(
                id=image.id,
                url=safe_url(image.source_url) if uid else image_url(image.cdn_key),
                thumb_url=image_url(thumb_key),
                width=image.width,
                height=image.height,
                thumb_width=image.thumb_width if has_thumb else image.width,
                thumb_height=image.thumb_height if has_thumb else image.height,
                alt=_alt(first.caption_en, image.title_en, kind_label, verses),
                title_en=image.title_en,
                title_he=image.title_he,
                caption_en=first.caption_en or image.title_en,
                caption_he=first.caption_he or image.title_he,
                word=first.word,
                why=first.why,
                verses=verses,
                first_verse=first.verse_start,
                verse_numbers=tuple(
                    sorted(
                        {
                            n
                            for u in group
                            for n in range(
                                u.verse_start, min(u.verse_end, u.verse_start + 60) + 1
                            )
                        }
                    )
                ),
                kind=image.kind,
                kind_label=kind_label,
                credit=credit_line(image),
                review_status=image.review_status if preview else "",
                review_status_label=(
                    Image.ReviewStatus(image.review_status).label if preview else ""
                ),
                sensitive=image.sensitive if preview else False,
                flag_type=image.rav_flag_type if preview else "",
                flag_note=image.rav_flag_note if preview else "",
                model_id=uid,
                embed_url=embed_url(uid) if uid else "",
            )
        )
    return result


@dataclass(frozen=True)
class UsePlace:
    book_slug: str
    book_title: str
    chapter: int
    verses: str


@dataclass(frozen=True)
class CreditEntry:
    id: int
    thumb_url: str
    title: str
    kind_label: str
    credit: CreditLine
    attribution: str
    places: tuple[UsePlace, ...]


def credit_entries(*, three_d: bool = False) -> list[CreditEntry]:
    """Every public picture that is in use, with its credit and where it appears."""
    uses = (
        ImageUse.objects.filter(
            status=ImageUse.Status.CONFIRMED, image__in=public_images()
        )
        .select_related("image", "book")
        .order_by("book__group__corpus__sequence", "book__sequence", "chapter", "sort")
    )
    spans: dict[tuple[int, str, int], list[tuple[int, int]]] = {}
    book_titles: dict[str, str] = {}
    images: dict[int, Image] = {}
    order: dict[int, list[tuple[str, int]]] = {}
    for use in uses:
        images.setdefault(use.image_id, use.image)
        book_titles[use.book.slug] = use.book.title or use.book.slug
        spans.setdefault((use.image_id, use.book.slug, use.chapter), []).append(
            (use.verse_start, use.verse_end)
        )
        places = order.setdefault(use.image_id, [])
        if (use.book.slug, use.chapter) not in places:
            places.append((use.book.slug, use.chapter))
    entries: list[CreditEntry] = []
    for image_id, image in images.items():
        if image.kind == Image.Kind.STILL_3D.value and not (
            model_id(image) and three_d
        ):
            continue
        entries.append(
            CreditEntry(
                id=image_id,
                thumb_url=image_url(
                    image.thumb_cdn_key or ("" if model_id(image) else image.cdn_key)
                ),
                title=image.title_en or image.title_he,
                kind_label=Image.Kind(image.kind).label,
                credit=credit_line(image),
                attribution=image.attribution,
                places=tuple(
                    UsePlace(
                        book_slug=slug,
                        book_title=book_titles[slug],
                        chapter=chapter,
                        verses=verse_label(chapter, spans[(image_id, slug, chapter)]),
                    )
                    for slug, chapter in order[image_id]
                ),
            )
        )
    return entries
