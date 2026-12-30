"""Parasha Study: the Torah's sefarim and the parashot in them."""

from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import catalog, torah
from tssite.core.files import file_url
from tssite.people.api import player_name
from web.programs import get_program

from .common import render_page

PROGRAM = "parashastudy"


def _sponsor_lines(value: str | None) -> list[str]:
    """Split a sponsor on the two-character sequence backslash-n used in the data."""
    return (value or "").split("\\n")


def sefer_page(request: HttpRequest, sefer: str) -> HttpResponse:
    records = torah.sefer_records(sefer)
    if not records:
        raise Http404
    base = records[0]
    previous, following = catalog.neighbors(torah.sefer_order(), sefer)
    units = list(dict.fromkeys(record.unit for record in records))
    return render_page(
        request,
        "web/parasha/sefer.html",
        {
            "sefer_title": base.section_title,
            "sponsor_lines": _sponsor_lines(base.section_sponsor),
            "teachers": catalog.teachers_of(records),
            "units": [
                {
                    "label": f"Parashat {torah.to_title_case(unit)}",
                    "url": torah.parasha_path(sefer, unit),
                }
                for unit in units
            ],
            "previous_url": torah.sefer_path(previous) if previous else None,
            "next_url": torah.sefer_path(following) if following else None,
        },
        program=PROGRAM,
    )


def parasha_page(request: HttpRequest, sefer: str, parasha: str) -> HttpResponse:
    parts = torah.parasha_records(sefer, parasha)
    if not parts:
        raise Http404
    first = parts[0]

    # ?part=N picks the part that is selected when the page opens
    try:
        selected = int(request.GET.get("part", 1)) - 1
    except ValueError:
        selected = 0
    if not 0 <= selected < len(parts):
        selected = 0

    section_label = f"{first.section_name or 'Sefer'} {first.section_title or sefer}"
    unit_label = f"{first.unit_name or 'Parashat'} {first.unit_title or parasha}"

    players = []
    for i, part in enumerate(parts):
        teacher = part.teacher
        names = (
            (teacher.title, teacher.fname, teacher.mname, teacher.lname)
            if teacher
            else ("", "", None, "")
        )
        players.append(
            {
                "index": i,
                "hidden": i != selected,
                "now_playing": f"{part.part_name or ''} {part.part or ''}",
                "dock_title": f"{unit_label}, Part {part.part}",
                "title": part.part_title,
                "image": teacher.image_url if teacher else None,
                "teacher": player_name(*names),
                "bio": teacher.short_bio if teacher else "",
                "audio": file_url(part.audio),
                "tabs": None,
            }
        )

    part_items = [
        {
            "index": i,
            "number": part.part,
            "label": torah.part_label(part),
            "selected": i == selected,
        }
        for i, part in enumerate(parts)
    ]

    chapters = torah.torah_text(sefer, parts, selected)
    tabs = [
        {
            "index": i + 1,
            "label": f"Part {part.part}",
            "range": torah.part_range(part),
        }
        for i, part in enumerate(parts)
    ]

    previous, following = catalog.neighbors(torah.parasha_order(sefer), parasha)
    return render_page(
        request,
        "web/parasha/parasha.html",
        {
            "section_label": section_label,
            "unit_label": unit_label,
            "sponsor": first.section_sponsor,
            "sponsor_lines": _sponsor_lines(first.section_sponsor),
            "unit_sponsor": first.unit_sponsor,
            "sefer_url": torah.sefer_path(sefer),
            "previous_url": torah.parasha_path(sefer, previous) if previous else None,
            "next_url": torah.parasha_path(sefer, following) if following else None,
            "part_items": part_items,
            "players": players,
            "tabs": tabs,
            "chapters": chapters,
            "program_rgb": get_program(PROGRAM)["main_rgb"],
        },
        program=PROGRAM,
    )
