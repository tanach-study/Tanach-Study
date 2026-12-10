"""Schedules: a list of them, and a page for each with today's perek, a
calendar and list of what is coming, and its pauses.

Adding a pause or a schedule needs login, which does not exist yet, so those
forms are shown but cannot be saved (see schedules.js).

A pause is shown with the start and end dates it is stored with. The calendar
hatches the days Schedule.get_classes skips for it (`max(1, (end - start).days)`
days from the start), so it always agrees with the classes it shows.
"""

import calendar
import datetime
import uuid

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render

from tssite.catalog.api import Lesson, schedule_lesson_count
from tssite.core.paths import perek_path
from tssite.schedules.api import (
    ENDORSEMENT,
    DayKind,
    DayPlan,
    Schedule,
    SchedulePause,
    featured_by_slug,
    featured_schedules,
    get_program,
    local_today,
    schedule_day,
    track_of,
)

from .common import Context
from .learner import StepView, long_day, short_day, step_views
from .marketing import base_context

LIST_DAYS_BEFORE = 7
LIST_DAYS_AFTER = 30
CALENDAR_MONTHS_AFTER = 2


def _day(d: datetime.date) -> str:
    return f"{d:%a %b} {d.day}"


def _range(first: datetime.date, last: datetime.date) -> str:
    return _day(first) if first == last else f"{_day(first)} – {_day(last)}"


def _label(record: Lesson) -> str:
    return f"{record.section_title} {record.unit}"


def _paused_days(pause: SchedulePause) -> tuple[datetime.date, datetime.date]:
    """The first and last day a pause skips."""
    days = max(1, (pause.end_date - pause.start_date).days)
    return pause.start_date, pause.start_date + datetime.timedelta(days=days - 1)


def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + n
    return index // 12, index % 12 + 1


def _month_end(year: int, month: int) -> datetime.date:
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def _audio(record: Lesson) -> str:
    """The address to play today, or "" when it is not recorded or being restored."""
    return record.audio_src if record.audio_state == "ready" else ""


def _next_up(schedule: Schedule, today: datetime.date) -> tuple[Lesson | None, str]:
    """Today's class as (label, record), or a sentence about why there is none."""
    if schedule.start_date > today:
        return None, f"Starts {_day(schedule.start_date)}"
    items = schedule.get_classes(until=today)
    if items and items[-1][0] == today:
        return items[-1][1], _label(items[-1][1])
    return None, "No class today"


FEATURED_DAYS_AHEAD = 14


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return datetime.datetime.now(datetime.UTC)


def _featured_plan(schedule: Schedule, day: datetime.date) -> DayPlan:
    pauses = list(schedule.schedulepause_set.all())
    return schedule_day(schedule, day, pauses, None, schedule.calendar)


def _plan_text(plan: DayPlan, steps: list[StepView]) -> str:
    if plan.kind == DayKind.LEARN and steps:
        return " · ".join(step.label for step in steps)
    if plan.kind == DayKind.REVIEW:
        return plan.note or "Review the week"
    if plan.kind == DayKind.REST and plan.reason:
        return f"No class today: {plan.reason[0]}"
    if plan.kind == DayKind.NOT_STARTED and plan.next_day:
        return f"Starts {_day(plan.next_day)}"
    if plan.kind == DayKind.FINISHED:
        return "Finished"
    return "No class today"


def _featured_card(schedule: Schedule) -> Context:
    track = track_of(schedule.track)
    program = get_program(track.program)
    today = local_today(schedule.timezone, _now())
    plan = _featured_plan(schedule, today)
    return {
        "id": str(schedule.id),
        "name": schedule.name,
        "url": f"/schedules/{schedule.slug or schedule.id}/",
        "track": track,
        "program": program,
        "next_up": _plan_text(plan, step_views(list(plan.steps))),
        "percent": plan.percent,
        "calendar_driven": track.calendar_driven,
    }


def schedule_list(request: HttpRequest) -> HttpResponse:
    today = datetime.date.today()
    total = schedule_lesson_count()
    rows: list[Context] = []
    for schedule in Schedule.objects.public().filter(is_featured=False):
        _record, text = _next_up(schedule, today)
        done = len(schedule.get_classes(until=today))
        rows.append(
            {
                "name": schedule.name,
                "url": f"/schedules/{schedule.id}/",
                "next_up": text,
                "started": schedule.start_date,
                "percent": min(100, done * 100 // total) if total else 0,
                "pauses": schedule.schedulepause_set.count(),
            }
        )
    context = base_context(request, "Schedules", "/schedules/")
    context["schedules"] = rows
    context["featured"] = [_featured_card(s) for s in featured_schedules()]
    context["endorsement"] = ENDORSEMENT
    return render(request, "web/schedules/list.html", context)


def schedule_by_slug(request: HttpRequest, slug: str) -> HttpResponse:
    """/schedules/shnayim-leyom/: the readable address of a featured schedule."""
    schedule = featured_by_slug(slug)
    if schedule is None:
        raise Http404
    return _featured_page(request, schedule)


def _featured_page(request: HttpRequest, schedule: Schedule) -> HttpResponse:
    """A featured schedule: today's steps, the next two weeks, and Follow.

    The page is the same for every visitor (it is cached); follow.js asks
    /accounts/schedules/following/ whether the visitor follows it.
    """
    track = track_of(schedule.track)
    program = get_program(track.program)
    today = local_today(schedule.timezone, _now())
    plan = _featured_plan(schedule, today)
    steps = step_views(list(plan.steps))
    units = None if track.calendar_driven else track.units()
    pauses = list(schedule.schedulepause_set.all())
    days: list[Context] = []
    for n in range(1, FEATURED_DAYS_AHEAD + 1):
        day = today + datetime.timedelta(days=n)
        later = schedule_day(schedule, day, pauses, units, schedule.calendar)
        if later.kind == DayKind.FINISHED:
            break
        later_steps = (
            step_views(list(later.steps)) if later.kind == DayKind.LEARN else []
        )
        days.append(
            {
                "date": short_day(day),
                "kind": later.kind.value,
                "text": _plan_text(later, later_steps),
                "steps": later_steps,
            }
        )
    path = f"/schedules/{schedule.slug or schedule.id}/"
    context = base_context(request, schedule.name, path, wide=True)
    context.update(
        {
            "schedule": schedule,
            "track": track,
            "program": program,
            "endorsement": ENDORSEMENT,
            "today": long_day(today),
            "plan": plan,
            "kind": plan.kind.value,
            "headline": _plan_text(plan, steps),
            "steps": steps,
            "days": days,
            "calendar_driven": track.calendar_driven,
            "skips_shabbat": track.key != "daf-yomi",
            "print_url": f"/print/week/?schedule={schedule.slug}"
            if settings.PRINT_CENTER_ENABLED and schedule.slug
            else "",
        }
    )
    return render(request, "web/schedules/featured.html", context)


def schedule_detail(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    # A learner's own schedule is theirs alone (it is under /accounts/schedule/)
    schedule = get_object_or_404(Schedule.objects.public(), id=schedule_id)
    if schedule.is_featured:
        return _featured_page(request, schedule)
    today = datetime.date.today()
    pauses = list(schedule.schedulepause_set.all())

    # Show the month of today (or of the start date, if it has not come), and
    # two more after it.
    anchor = max(today, schedule.start_date)
    first_year, first_month = schedule.start_date.year, schedule.start_date.month
    last_year, last_month = _add_months(
        anchor.year, anchor.month, CALENDAR_MONTHS_AFTER
    )
    by_date = dict(schedule.get_classes(until=_month_end(last_year, last_month)))
    paused: set[datetime.date] = set()
    for pause in pauses:
        first, last = _paused_days(pause)
        paused.update(
            first + datetime.timedelta(days=n) for n in range((last - first).days + 1)
        )

    months: list[Context] = []
    year, month = first_year, first_month
    while (year, month) <= (last_year, last_month):
        weeks: list[list[Context | None]] = []
        for week in calendar.Calendar(firstweekday=6).monthdatescalendar(year, month):
            cells: list[Context | None] = []
            for d in week:
                if d.month != month:
                    cells.append(None)
                    continue
                record = by_date.get(d)
                if d in paused:
                    kind, text = "paused", "Paused"
                elif record is not None:
                    kind, text = "class", _label(record)
                elif d < schedule.start_date:
                    kind, text = "before", ""
                else:
                    kind, text = "off", "Shabbat" if d.weekday() == 5 else "No class"
                cells.append(
                    {
                        "day": d.day,
                        "kind": kind,
                        "text": text,
                        "today": d == today,
                        "past": d < today,
                    }
                )
            weeks.append(cells)
        months.append(
            {
                "title": f"{calendar.month_name[month]} {year}",
                "current": (year, month) == (anchor.year, anchor.month),
                "weeks": weeks,
            }
        )
        year, month = _add_months(year, month, 1)

    # The list: a week back to a month ahead, with pauses between the days
    window_start = today - datetime.timedelta(days=LIST_DAYS_BEFORE)
    window_end = today + datetime.timedelta(days=LIST_DAYS_AFTER)
    events: list[tuple[datetime.date, int, Context]] = [
        (
            d,
            1,
            {
                "kind": "class",
                "date": _day(d),
                "text": _label(record),
                "today": d == today,
                "past": d < today,
            },
        )
        for d, record in by_date.items()
        if window_start <= d <= window_end
    ]
    for pause in pauses:
        if pause.end_date >= window_start and pause.start_date <= window_end:
            events.append(
                (
                    pause.start_date,
                    0,
                    {
                        "kind": "paused",
                        "date": _range(pause.start_date, pause.end_date),
                        "text": "Paused",
                    },
                )
            )
    rows = [e[2] for e in sorted(events, key=lambda e: (e[0], e[1]))]

    pause_list: list[Context] = [
        {
            "range": _range(pause.start_date, pause.end_date),
            "status": "Past"
            if pause.end_date < today
            else "Now"
            if pause.start_date <= today
            else "Upcoming",
        }
        for pause in pauses
    ]

    record, headline = _next_up(schedule, today)
    context = base_context(
        request, schedule.name, f"/schedules/{schedule.id}/", wide=True
    )
    context.update(
        {
            "schedule": schedule,
            "today": today,
            "headline": headline,
            "today_link": perek_path(record.section, record.unit) if record else None,
            "today_audio": _audio(record) if record else "",
            "today_state": record.audio_state if record else "",
            "months": months,
            "rows": rows,
            "window": f"{_day(window_start)} – {_day(window_end)}",
            "pauses": pause_list,
            "classes_so_far": sum(1 for d in by_date if d <= today),
            "feed_url": f"/feeds/rss/schedule/{schedule.id}",
        }
    )
    return render(request, "web/schedules/detail.html", context)
