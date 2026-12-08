"""Mishna Study: masechtot and perakim."""

import datetime
import math

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import catalog, mishna
from tssite.content.api import FurtherLink, for_mishna
from tssite.library.api import gematriya
from tssite.media.api import videos_for_perek
from tssite.people.api import player_name
from tssite.schedules.api import (
    hebrew_year,
    local_today,
    plan_for,
    range_label,
    range_label_he,
    year_day,
    year_learning_days,
    yomit_file,
    yomit_refs,
)
from web.programs import get_program

from .common import Context, render_page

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


def _further(seder: str, masechet: str, perek: str) -> list[FurtherLink]:
    """Go further for a perek of Mishna (not for HaRambam's introduction)."""
    if seder == "introduction":
        return []
    english = next(
        (name for name, slug in mishna.ENGLISH_NAMES.items() if slug == masechet), ""
    )
    return for_mishna(masechet, english, perek)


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
                "audio": record.audio_src,
                "audio_state": record.audio_state,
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
            "further": _further(seder, masechet, perek),
            "watch_cards": videos_for_perek((mishna.MISHNA_DIVISION,), masechet, perek),
            "text": {
                "chapter": chapter,
                "chapter_hebrew": gematriya(chapter) if chapter is not None else "",
                "rows": mishna.mishna_verses(hebrew, english),
            },
            "program_rgb": get_program(PROGRAM)["main_rgb"],
        },
        program=PROGRAM,
    )


PAGE_TIMEZONE = "America/New_York"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def _refs(refs: list[mishna.MishnaRef]) -> list[Context]:
    """Today's mishnayot by perek, each perek once with its page and how many
    mishnayot have no recording yet."""
    groups: dict[tuple[str, str, int], list[mishna.MishnaRef]] = {}
    for ref in refs:
        groups.setdefault((ref.seder, ref.masechet, ref.perek), []).append(ref)
    return [
        {
            "label": f"{group[0].title} {perek}",
            "hebrew": f"{mishna.hebrew_name(masechet)} {gematriya(perek)}",
            "url": f"/mishna-study/perek/{seder}/{masechet}/{perek}/",
            "first": group[0].mishna,
            "last": group[-1].mishna,
            "missing": sum(1 for r in group if r.recording_id is None),
        }
        for (seder, masechet, perek), group in groups.items()
    ]


def year_page(request: HttpRequest, year: int | None = None) -> HttpResponse:
    """/mishna-study/year/ and /mishna-study/year/<hebrew-year>/: the year's one
    daily number with its math, today's range, and the week ahead. Behind
    MISHNA_YEAR_PUBLISHED (decision D-12; off by default: 404)."""
    if not settings.MISHNA_YEAR_PUBLISHED:
        raise Http404
    today = local_today(PAGE_TIMEZONE, _now())
    this_year = hebrew_year(today)
    plan = plan_for(year or this_year)
    if plan is None:
        raise Http404
    learning = year_learning_days(plan.year)
    context: Context = {
        "plan": plan,
        "hebrew_year": gematriya(plan.year % 1000),
        "exact": f"{plan.total / plan.learning_days:.2f}",
        "finish_day": learning[math.ceil(plan.total / plan.count) - 1],
        "spare_days": plan.learning_days - math.ceil(plan.total / plan.count),
        "total": f"{plan.total:,}",
        "previous": plan_for(plan.year - 1),
        "next": plan_for(plan.year + 1),
        "is_current": plan.year == this_year,
        "yomit_credit": yomit_file().source,
    }
    if plan.year == this_year:
        found = year_day(today)
        refs = found[1] if found else []
        done_days = sum(1 for d in learning if d < today)
        done = min(plan.total, done_days * plan.count)
        week: list[Context] = []
        day = today
        while len(week) < 7 and day <= plan.end:
            day_refs = (year_day(day) or (plan, []))[1]
            week.append(
                {
                    "date": f"{day:%a %b} {day.day}",
                    "label": range_label(day_refs),
                    "hebrew": range_label_he(day_refs),
                    "rest": not day_refs,
                    "is_today": day == today,
                }
            )
            day += datetime.timedelta(days=1)
        yomit = yomit_refs(today)
        context |= {
            "today": f"{today:%A, %B} {today.day}",
            "today_label": range_label(refs),
            "today_hebrew": range_label_he(refs),
            "today_count": len(refs),
            "today_groups": _refs(refs),
            "missing": sum(1 for r in refs if r.recording_id is None),
            "is_rest": not refs and today not in learning,
            "done": f"{done:,}",
            "percent": round(100 * done / plan.total),
            "day_number": done_days + 1,
            "week": week,
            "yomit_label": range_label(yomit),
            "yomit_hebrew": range_label_he(yomit),
        }
    return render_page(request, "web/mishna/year.html", context, program=PROGRAM)
