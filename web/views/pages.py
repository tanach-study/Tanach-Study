"""Pages that are built from the static JSON files in web/data/."""

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.templatetags.static import static

from tssite.core.paths import (
    offset_classes_for_chapters,
    offset_classes_for_parts,
    perek_path,
    with_trailing_slash,
)
from web.schemas import PartLink, parts_file
from web.schemas import yerushalmi as load_yerushalmi

from .common import Context, render_page


def _parts_lists(
    data: dict[str, list[PartLink]], titles: tuple[tuple[str, str], ...]
) -> list[Context]:
    """Turn a parts.json section into the lists the parts template renders."""
    lists: list[Context] = []
    for key, title in titles:
        books = data[key]
        lists.append(
            {
                "title": title,
                "books": [
                    {
                        "name": book.name,
                        "url": with_trailing_slash(book.url),
                        "active": book.active,
                        "offset": offset_classes_for_parts(len(books), i),
                    }
                    for i, book in enumerate(books)
                ],
            }
        )
    return lists


SEDARIM = (
    ("zeraim", "Zeraim"),
    ("moed", "Moed"),
    ("nashim", "Nashim"),
    ("nezikin", "Nezikin"),
    ("kadashim", "Kadashim"),
    ("taharot", "Taharot"),
)


def mishna_parts(request: HttpRequest) -> HttpResponse:
    data = parts_file("mishna_parts")
    lists = _parts_lists(data, (*SEDARIM, ("introduction", "Introduction")))
    # The sponsor heading is hardcoded here, as it is in the Gatsby site
    return render_page(
        request,
        "web/parts.html",
        {
            "card_class": "msred",
            "sponsor_heading": 'In Loving Memory of Mr. Ovadia Buddy Sutton A"H',
            "heading": "Sedarim",
            "lists": lists,
        },
        program="mishnastudy",
    )


def talmud_parts(request: HttpRequest) -> HttpResponse:
    data = parts_file("talmud_parts")
    return render_page(
        request,
        "web/parts.html",
        {"card_class": "talmudgold", "lists": _parts_lists(data, SEDARIM)},
        program="talmudstudy",
    )


def yerushalmi(request: HttpRequest) -> HttpResponse:
    data = load_yerushalmi()
    sections: list[Context] = []
    for title, section_books in (
        ("Torah", data.torah),
        ("Neviim", data.neviim),
        ("Ketuvim", data.ketuvim),
        ("Mishna", data.mishna),
    ):
        books: list[Context] = []
        for book in section_books:
            chapters = book.chapters
            books.append(
                {
                    "title": book.title,
                    "modifier": book.modifier or "Sefer",
                    "notes": book.notes or None,
                    "unavailable": book.unavailable,
                    "chapters": [
                        {
                            "label": f"{book.name} {chapter.number}",
                            "url": with_trailing_slash(chapter.path)
                            if chapter.path
                            else perek_path(book.name, str(chapter.number)),
                            "offset": offset_classes_for_chapters(len(chapters), i),
                        }
                        for i, chapter in enumerate(chapters)
                    ],
                }
            )
        sections.append({"title": title, "books": books})
    return render_page(request, "web/yerushalmi.html", {"sections": sections})


ICON_SIZES = (48, 72, 96, 144, 192, 256, 384, 512)


def manifest(request: HttpRequest) -> HttpResponse:
    """The web app manifest the Gatsby manifest plugin generated."""
    return JsonResponse(
        {
            "name": "Tanach Study",
            "short_name": "TS",
            "description": "Tanach Study is a modern, web based platform for the study of the 24 books ofTanach",
            "start_url": "/",
            "background_color": "#009fc1",
            "theme_color": "#009fc1",
            "display": "minimal-ui",
            "icons": [
                {
                    "src": static(f"web/icons/icon-{size}x{size}.png"),
                    "sizes": f"{size}x{size}",
                    "type": "image/png",
                }
                for size in ICON_SIZES
            ],
        },
        content_type="application/manifest+json",
    )
