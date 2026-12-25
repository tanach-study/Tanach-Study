"""The library: every recording, with filters for program, teacher and sefer."""

from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse

from tssite.catalog.api import library

from .common import render_page


def _int(value: str) -> int:
    return int(value) if value.isdigit() else 1


def _url(filters: library.Filters, page: int = 1) -> str:
    query = {
        "program": filters.program,
        "teacher": filters.teacher,
        "sefer": filters.sefer,
    }
    params = {k: v for k, v in query.items() if v}
    if page > 1:
        params["page"] = str(page)
    return "/library/?" + urlencode(params) if params else "/library/"


def library_page(request: HttpRequest) -> HttpResponse:
    get = request.GET
    filters = library.Filters(
        program=get.get("program", ""),
        teacher=get.get("teacher", ""),
        sefer=get.get("sefer", ""),
        page=_int(get.get("page", "1")),
    )
    page = library.library_page(filters)
    chips = [
        {
            "key": key,
            "name": name,
            "active": key == filters.program,
            "url": _url(library.Filters(program="" if key == filters.program else key)),
        }
        for key, name, _ in library.PROGRAMS
    ]
    return render_page(
        request,
        "web/library/index.html",
        {
            "page": page,
            "filters": filters,
            "chips": chips,
            "narrowed": bool(filters.teacher or filters.sefer),
            "reset_url": _url(library.Filters(program=filters.program)),
            "previous_url": _url(filters, page.number - 1) if page.number > 1 else "",
            "next_url": _url(filters, page.number + 1)
            if page.number < page.pages
            else "",
            "first": (page.number - 1) * library.PAGE_SIZE + 1,
            "last": (page.number - 1) * library.PAGE_SIZE + len(page.rows),
        },
    )
