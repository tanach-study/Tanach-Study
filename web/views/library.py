"""The library: every recording, every track, filtered by program, teacher and sefer."""

from collections.abc import Mapping
from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse
from django.utils.translation import gettext

from tssite.catalog.api import library, programs
from tssite.schedules.api import PROGRAMS

from .common import Context, render_page

PROGRAM = "tanachstudy"


def _filters(query: Mapping[str, str]) -> library.Filters:
    program = query.get("program", "")
    sort = query.get("sort", "site")
    page = query.get("page", "1")
    return library.Filters(
        program=program if program in programs.PROGRAM_CORPORA else "",
        teacher=query.get("teacher", "")[:120],
        sefer=query.get("sefer", "")[:120],
        video=query.get("video") == "1",
        teamim=query.get("teamim") == "1",
        sort=sort if sort in library.SORTS else "site",
        page=int(page) if page.isdigit() and int(page) < 10_000 else 1,
    )


def _address(filters: library.Filters, **changes: object) -> str:
    """The library's address for these filters with some changed (page resets
    unless it is one of the changes). Only what is set goes in the query."""
    values: dict[str, object] = {
        "program": filters.program,
        "teacher": filters.teacher,
        "sefer": filters.sefer,
        "video": "1" if filters.video else "",
        "teamim": "1" if filters.teamim else "",
        "sort": "" if filters.sort == "site" else filters.sort,
        "page": "",
        **changes,
    }
    query = urlencode({k: v for k, v in values.items() if v not in ("", None, 1)})
    return f"/library/?{query}" if query else "/library/"


def index(request: HttpRequest) -> HttpResponse:
    filters = _filters(request.GET)
    page = library.browse(filters)
    known = {option.value for option in page.programs}
    chips: list[Context] = [
        {
            "name": gettext("Everything"),
            "hebrew": "",
            "colour": "#444444",
            "url": _address(filters, program="", teacher="", sefer=""),
            "active": not filters.program,
        }
    ]
    for program in PROGRAMS:
        if program.key not in known:
            continue
        chips.append(
            {
                "name": program.name,
                "hebrew": program.hebrew,
                "colour": program.colour,
                # Another program's teachers and sefarim are a different list
                "url": _address(filters, program=program.key, teacher="", sefer=""),
                "active": filters.program == program.key,
            }
        )
    narrowed = bool(filters.teacher or filters.sefer or filters.video or filters.teamim)
    context: Context = {
        "filters": filters,
        "page": page,
        "chips": chips,
        "narrowed": narrowed,
        "reset_url": _address(
            library.Filters(program=filters.program, sort=filters.sort)
        ),
        "previous_url": _address(filters, page=page.number - 1)
        if page.number > 1
        else "",
        "next_url": _address(filters, page=page.number + 1)
        if page.number < page.pages
        else "",
        "newest_url": _address(filters, sort="newest"),
        "site_url": _address(filters, sort="site"),
        "first": (page.number - 1) * library.PAGE_SIZE + 1,
        "last": (page.number - 1) * library.PAGE_SIZE + len(page.rows),
    }
    return render_page(request, "web/library/index.html", context, program=PROGRAM)
