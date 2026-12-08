"""Parasha Study: the Torah's sefarim and the parashot in them."""

import datetime

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import (
    Lesson,
    catalog,
    lessons_by_id,
    parasha_plus,
    programs,
    torah,
)
from tssite.content.api import three_d_parasha_links
from tssite.media.api import videos_for_perek
from tssite.people.api import player_name, reader_name
from tssite.schedules.api import (
    Week,
    hebrew_date,
    local_today,
    shabbat_of,
    weeks_file,
)
from tssite.schedules.api import (
    day_number as day_of_week,
)
from tssite.schedules.api import (
    week_for as parasha_week,
)
from web.programs import get_program

from .common import Context, render_page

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
                "title": part.part_title,
                "image": teacher.image_url if teacher else None,
                "teacher": player_name(*names),
                "bio": teacher.short_bio if teacher else "",
                "audio": part.audio_src,
                "audio_state": part.audio_state,
                "recording_id": part.id,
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
            "watch_cards": videos_for_perek(("torah", "parasha"), sefer, parasha),
            "tabs": tabs,
            "three_d_links": three_d_parasha_links(sefer, parasha)
            if settings.THREE_D_ENABLED
            else [],
            "tikkun_url": torah.tikkun_path(sefer, parasha)
            if torah.tikkun_parts(parts)
            else "",
            "chapters": chapters,
            "program_rgb": get_program(PROGRAM)["main_rgb"],
        },
        program=PROGRAM,
    )


def tikkun(request: HttpRequest, sefer: str, parasha: str) -> HttpResponse:
    """GET /parasha-study/perakim/<sefer>/<parasha>/tikkun/[?part=N]: the text with
    ניקוד and טעמים beside the same text as a Torah scroll has it (spec 37)."""
    listen = settings.TEAMIM_WORD_FOLLOW_ENABLED
    parts = torah.parasha_records(sefer, parasha, teamim=listen)
    if not parts:
        raise Http404
    available = torah.tikkun_parts(parts)
    if not available:
        raise Http404
    wanted = request.GET.get("part", "")
    numbers = [n for n, _p, _r in available]
    part_number = int(wanted) if wanted.isdigit() and int(wanted) in numbers else None
    rows = torah.tikkun_rows(sefer, parts, part_number)
    first = parts[0]
    return render_page(
        request,
        "web/parasha/tikkun.html",
        {
            "page_title": f"Tikkun: {first.unit_name or 'Parashat'} {first.unit_title or parasha}",
            "section_label": f"{first.section_name or 'Sefer'} {first.section_title or sefer}",
            "unit_label": f"{first.unit_name or 'Parashat'} {first.unit_title or parasha}",
            "parasha_url": torah.parasha_path(sefer, parasha),
            "tikkun_url": torah.tikkun_path(sefer, parasha),
            "part_number": part_number,
            "parts": [
                {
                    "number": n,
                    "label": torah.part_label(p) or f"Part {n}",
                    "url": f"{torah.tikkun_path(sefer, parasha)}?part={n}",
                    "selected": n == part_number,
                }
                for n, p, _r in available
            ],
            "rows": rows,
            "readings": _tikkun_readings(parts, part_number) if listen else [],
            "range_label": (
                f"{rows[0]['chapter']}:{rows[0]['number']} – "
                f"{rows[-1]['chapter']}:{rows[-1]['number']}"
                if rows
                else ""
            ),
        },
        program=PROGRAM,
    )


def _tikkun_readings(parts: list[Lesson], part_number: int | None) -> list[Context]:
    """The טעמים readings of the chosen part, to follow word by word in the
    תיקון (spec 50). Sephardic readers first."""
    if part_number is None:
        return []
    found = [
        item
        for lesson in parts
        if lesson.part == str(part_number)
        for item in lesson.teamim
        if item.audio_src
    ]
    found.sort(key=lambda item: programs.tradition_rank(item.reader))
    return [
        {
            "id": item.id,
            "src": item.audio_src,
            "name": reader_name(
                item.reader.title,
                item.reader.fname,
                item.reader.mname,
                item.reader.lname,
            )
            if item.reader
            else "",
        }
        for item in found
    ]


DAY_NAMES = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri")
# "Today" on this cached page is the day in New York, like the other public pages
PAGE_TIMEZONE = "America/New_York"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _parts_by_day(week: Week) -> list[Context]:
    """The six days, each with Part k of every parasha of the week."""
    by_parasha = [
        (sefer, slug, torah.parasha_parts(sefer, slug)) for sefer, slug in week.parashot
    ]
    ids = [
        i for _s, _p, parts in by_parasha for part in parts for i in part.recording_ids
    ]
    lessons = lessons_by_id(ids)
    days: list[Context] = []
    for k in range(1, 7):
        items: list[Context] = []
        for sefer, slug, parts in by_parasha:
            if k > len(parts):
                continue
            lesson = lessons.get(parts[k - 1].recording_ids[0])
            if lesson is None:
                continue
            items.append(
                {
                    "label": f"{lesson.unit_title or torah.to_title_case(slug)}, part {lesson.part}",
                    "url": f"{torah.parasha_path(sefer, slug)}?part={k}",
                    "audio": lesson.audio_src,
                    "audio_state": lesson.audio_state,
                    "recording_id": lesson.id,
                }
            )
        days.append(
            {
                "number": k,
                "name": DAY_NAMES[k - 1],
                "items": items,
                "aliyot": "" if items else week.aliyot_for(k),
            }
        )
    return days


def this_week(request: HttpRequest) -> HttpResponse:
    """/parasha-study/this-week/: the week's parasha, haftara (Sephardim first)
    and Parasha Plus classes, and the six daily parts (?calendar=israel for the
    reading in Israel)."""
    calendar = "israel" if request.GET.get("calendar") == "israel" else "diaspora"
    today = local_today(PAGE_TIMEZONE, _now())
    week = parasha_week(today, calendar)
    if week is None:
        raise Http404
    shabbat = shabbat_of(today)
    plus: list[Context] = []
    for sefer, slug in week.parashot:
        for lesson in parasha_plus.plus_for_parasha(sefer, slug):
            plus.append(
                {
                    "track": lesson.segment_title
                    or torah.to_title_case(lesson.segment or ""),
                    "label": lesson.unit_title or torah.to_title_case(slug),
                    "url": parasha_plus.sefer_path(lesson.segment or "", sefer),
                }
            )
    number = day_of_week(today)
    return render_page(
        request,
        "web/parasha/this_week.html",
        {
            "week": week,
            "calendar": calendar,
            "shabbat": f"{shabbat:%A, %B} {shabbat.day}",
            "hebrew_shabbat": hebrew_date(shabbat),
            "days": _parts_by_day(week) if not week.is_holiday else [],
            "today_number": number,
            "is_shabbat": number == 7,
            "plus": plus,
            "credit": weeks_file().source,
            "parasha_urls": [
                {
                    "label": torah.to_title_case(slug),
                    "url": torah.parasha_path(sefer, slug),
                }
                for sefer, slug in week.parashot
            ],
        },
        program=PROGRAM,
    )
