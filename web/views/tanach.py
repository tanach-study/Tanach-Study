"""Tanach Study: the sefarim of Neviim and Ketuvim and their perakim."""

from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import catalog
from tssite.core.files import file_url
from tssite.core.paths import perek_path
from tssite.library.api import summaries, texts
from tssite.people.api import Teacher, player_name, reader_name
from web.programs import DEFAULT_PROGRAM

from .common import render_page
from .perek_sections import (
    FurtherReading,
    perek_teachers,
    perek_videos,
)


def sefer(request: HttpRequest, sefer: str) -> HttpResponse:
    records = catalog.nach_sefer_records(sefer)
    if not records:
        raise Http404
    base = records[0]
    previous, following = catalog.neighbors(catalog.nach_sefer_order(), sefer)
    units = list(dict.fromkeys(record.unit for record in records))
    return render_page(
        request,
        "web/tanach/sefer.html",
        {
            "sefer_title": base.section_title,
            "sponsor": base.section_sponsor,
            "teachers": catalog.teachers_of(records),
            "units": [
                # Gatsby compared the unit string to the number 0, so the
                # introduction (unit "0") is labeled "Perek 0"
                {"label": f"Perek {unit}", "url": perek_path(sefer, unit)}
                for unit in units
            ],
            "previous_url": catalog.sefer_path(previous) if previous else None,
            "next_url": catalog.sefer_path(following) if following else None,
        },
        program=DEFAULT_PROGRAM,
    )


def teacher_name(teacher: Teacher | None) -> str:
    """The teacher as the player shows them ("" for none)."""
    if teacher is None:
        return ""
    return player_name(teacher.title, teacher.fname, teacher.mname, teacher.lname)


def _teacher_fields(teacher: Teacher | None) -> tuple[str | None, str, str]:
    if teacher is None:
        return None, "", ""
    return teacher.image_url, teacher_name(teacher), teacher.short_bio


def _step(current: str, step: tuple[str, str] | None) -> dict[str, str] | None:
    """A Previous/Next link: "Perek 3", or "Shofetim 1" when it leaves the sefer."""
    if step is None:
        return None
    sefer, perek = step
    label = (
        f"Perek {perek}"
        if sefer == current
        else f"{catalog.sefer_title(sefer)} {perek}"
    )
    return {"url": perek_path(sefer, perek), "label": label}


def perek(request: HttpRequest, sefer: str, perek: str) -> HttpResponse:
    records = catalog.nach_perek_records(sefer, perek)
    if not records:
        raise Http404
    selected = records[0]

    section_label = (
        f"{selected.section_name or 'Sefer'} {selected.section_title or sefer}"
    )
    unit_label = f"{selected.unit_name or 'Perek'} {perek}"

    many = len(records) > 1
    parts = []
    for i, record in enumerate(records):
        image, teacher, bio = _teacher_fields(record.teacher)
        teamim = [
            {
                "name": reader_name(
                    item.reader.title,
                    item.reader.fname,
                    item.reader.mname,
                    item.reader.lname,
                ),
                "tab": f"{item.reader.title} {item.reader.lname}",
                "src": file_url(item.audio),
            }
            for item in record.teamim
            if item.reader is not None
        ]
        parts.append(
            {
                "index": i,
                "recording_id": record.id,
                "hidden": i != 0,
                "now_playing": f"Perek {record.unit}",
                "title": record.unit_title,
                "image": image,
                "teacher": teacher,
                "bio": bio,
                "audio": file_url(record.audio),
                "tabs": [
                    {
                        "index": j,
                        "label": f"Part {(other.part or '').upper()}",
                        "active": j == i,
                    }
                    for j, other in enumerate(records)
                ]
                if many
                else None,
                "teamim": teamim,
            }
        )

    book_text = texts.load_text_file("tanach", selected.division).get(sefer)
    index = texts.chapter_index(perek)
    hebrew = texts.chapter_lines(book_text, index)
    english = texts.english_chapter_lines(book_text, index)
    hebrew_verses, english_verses, parallel_verses = texts.verse_rows(hebrew, english)

    sefer_url = catalog.sefer_path(sefer)
    previous_step, next_step = catalog.perek_steps(sefer, perek)
    # No source for further reading yet: the page draws nothing until one is wired in
    further_reading: list[FurtherReading] = []
    return render_page(
        request,
        "web/tanach/perek.html",
        {
            "page_title": f"{section_label} {unit_label}",
            "section_label": section_label,
            "sefer_url": sefer_url,
            "unit_label": unit_label,
            "breadcrumbs": [
                {"label": "Tanach Study", "url": "/tanach-study/"},
                {"label": selected.section_title or sefer, "url": sefer_url},
                {"label": unit_label, "url": None},
            ],
            "previous_step": _step(sefer, previous_step),
            "next_step": _step(sefer, next_step),
            "parts": parts,
            "teachers": perek_teachers(records),
            "videos": perek_videos(records, unit_label),
            "summaries": summaries.summaries_for_perek(
                sefer, perek, catalog.NACH_DIVISIONS
            ),
            "further_reading": further_reading,
            "text": {
                "hebrew": hebrew_verses,
                "english": english_verses,
                "parallel": parallel_verses,
            },
        },
        program=DEFAULT_PROGRAM,
    )
