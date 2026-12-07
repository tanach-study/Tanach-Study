"""The page of intros: every sefer of Nach, in order, with its introduction."""

from django.http import HttpRequest, HttpResponse

from tssite.catalog.api import catalog
from tssite.content.api import intros_by_sefer
from tssite.library.api import BOOKS

from .common import Context, render_page

PROGRAM = "tanachstudy"
DIVISIONS = (
    ("neviim_rishonim", "Neviim Rishonim", "נביאים ראשונים"),
    ("neviim_aharonim", "Neviim Aharonim", "נביאים אחרונים"),
    ("tere_assar", "Trei Asar", "תרי עשר"),
    ("ketuvim", "Ketuvim", "כתובים"),
)


def intros(request: HttpRequest) -> HttpResponse:
    found = intros_by_sefer()
    with_classes = set(catalog.nach_sefer_order())
    groups: list[Context] = []
    for key, name, hebrew in DIVISIONS:
        books: list[Context] = []
        for book in BOOKS:
            if book.file != key:
                continue
            intro = found.get(book.key)
            books.append(
                {
                    "slug": book.key,
                    "title": catalog.sefer_title(book.key) or book.english,
                    "hebrew": book.hebrew,
                    "intro": intro,
                    "url": catalog.sefer_path(book.key)
                    if book.key in with_classes
                    else "",
                }
            )
        groups.append({"name": name, "hebrew": hebrew, "books": books})
    return render_page(
        request, "web/tanach/intros.html", {"groups": groups}, program=PROGRAM
    )
