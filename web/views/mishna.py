"""Mishna Study: masechtot and perakim."""

from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import catalog, mishna
from tssite.core.files import file_url
from tssite.library.api import gematriya
from tssite.people.api import player_name
from web.programs import get_program

from .common import render_page

PROGRAM = "mishnastudy"


def masechet(request: HttpRequest, seder: str, masechet: str) -> HttpResponse:
    records = mishna.masechet_records(seder, masechet)
    if not records:
        raise Http404
    base = records[0]
    previous, following = catalog.neighbors(mishna.masechet_order(seder), masechet)
    units = list(dict.fromkeys(record.unit for record in records))
    return render_page(
        request,
        "web/mishna/masechet.html",
        {
            "division_sponsor": base.division_sponsor,
            "masechet_title": base.section_title,
            "sponsor": base.section_sponsor,
            # The masechet pages link to teachers with a plain <a href>, so
            # without the trailing slash that Gatsby's links have (Django
            # redirects either form to the page)
            "teachers": [
                {**teacher, "url": teacher["url"].rstrip("/")}
                for teacher in catalog.teachers_of(records)
            ],
            "units": [
                {
                    "label": f"Perek {unit}",
                    "url": mishna.perek_path(seder, masechet, unit),
                }
                for unit in units
            ],
            "previous_url": mishna.masechet_path(seder, previous) if previous else None,
            "next_url": mishna.masechet_path(seder, following) if following else None,
        },
        program=PROGRAM,
    )


def perek(request: HttpRequest, seder: str, masechet: str, perek: str) -> HttpResponse:
    mishnayot = mishna.perek_records(seder, masechet, perek)
    if not mishnayot:
        raise Http404
    base = mishnayot[0]

    # ?part=N opens the Nth mishna of the list (a position, not the mishna's number)
    try:
        selected = int(request.GET.get("part", 1)) - 1
    except ValueError:
        selected = 0
    if not 0 <= selected < len(mishnayot):
        selected = 0

    if seder == "introduction":
        page_title = "HaRambam's Introduction"
    else:
        page_title = " ".join(
            [
                f"{base.segment_name or 'Seder'} {base.segment_title or seder}",
                f"{base.section_name or 'Masechet'} {base.section_title or masechet}",
                f"{base.unit_name or 'Perek'} {base.unit_title or perek}",
            ]
        )

    items = []
    for i, record in enumerate(mishnayot):
        teacher = record.teacher
        names = (
            (teacher.title, teacher.fname, teacher.mname, teacher.lname)
            if teacher
            else ("", "", None, "")
        )
        items.append(
            {
                "index": i,
                "selected": i == selected,
                "hidden": i != selected,
                "label": f"{record.part_name or ''} {record.part or ''}: {record.part_title or ''}",
                "now_playing": record.part_name or "",
                "title": record.part_title,
                "image": teacher.image_url if teacher else None,
                "teacher": player_name(*names),
                "bio": teacher.short_bio if teacher else "",
                "audio": file_url(record.audio),
                "recording_id": record.id,
                "video": record.video_url,
            }
        )

    try:
        chapter = int(perek)
    except ValueError:
        chapter = None
    hebrew, english = mishna.perek_text(seder, masechet, perek)
    previous, following = catalog.neighbors(mishna.perek_order(seder, masechet), perek)
    return render_page(
        request,
        "web/mishna/perek.html",
        {
            "division_sponsor": base.division_sponsor,
            "page_title": page_title,
            "sponsor": base.section_sponsor,
            "previous_url": mishna.perek_path(seder, masechet, previous)
            if previous is not None
            else None,
            "next_url": mishna.perek_path(seder, masechet, following)
            if following is not None
            else None,
            "mishnayot": items,
            "text": {
                "chapter": chapter,
                "chapter_hebrew": gematriya(chapter) if chapter is not None else "",
                "rows": mishna.mishna_verses(hebrew, english),
            },
            "program_rgb": get_program(PROGRAM)["main_rgb"],
        },
        program=PROGRAM,
    )
