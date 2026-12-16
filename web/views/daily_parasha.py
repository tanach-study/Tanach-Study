"""The daily parasha: this week's parasha in six parts, Sunday to Friday, with
Shabbat for review (rule and edge cases in `tssite.schedules.parasha`).

One page for both calendars (the two differ on yom tov, and on the weeks around it). A day's class is released at the fixed
time `schedule_today` uses (05:00 at UTC-4 all year), for everyone; the calendar is
chosen by the page, not by the offset. The page reads the database (the recordings), so it is a `db_page`: CloudFront may show a visitor
yesterday's page for the first minutes after midnight.
"""

import datetime

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from tssite.catalog.api import Lesson, torah
from tssite.core.files import cdn_url, file_url
from tssite.schedules.api import (
    Calendar,
    DayKind,
    DayPlan,
    PartRef,
    Week,
    daily_parasha_plan,
    schedule_today,
    week_for,
)

from .common import Context
from .marketing import base_context

WEEKDAY = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Shabbat")
PATH = "/parasha-study/daily/"
CALENDARS: tuple[Calendar, ...] = ("diaspora", "israel")


def today_in(
    calendar: Calendar = "diaspora", now: datetime.datetime | None = None
) -> datetime.date:
    """The day whose class is out now (`schedule_today`: the day rolls over at the
    release time). `calendar` does not change the day, only which holidays apply."""
    return schedule_today(now)


def _day_label(day: datetime.date) -> str:
    return f"{day:%b} {day.day}"


class _Recordings:
    """The numbered parts of each parasha the page needs, asked for once."""

    def __init__(self) -> None:
        self._parts: dict[tuple[str, str], dict[int, Lesson]] = {}

    def lesson(self, ref: PartRef) -> Lesson | None:
        key = (ref.sefer, ref.parasha)
        if key not in self._parts:
            self._parts[key] = torah.daily_parts(ref.sefer, ref.parasha)
        return self._parts[key].get(ref.number)


def _parasha_name(ref: PartRef) -> str:
    return torah.to_title_case(ref.parasha)


def _step(ref: PartRef, week: Week, recordings: _Recordings) -> Context:
    """One part as the page shows it: a recording, or the aliyot to read instead."""
    lesson = recordings.lesson(ref)
    step: Context = {
        "parasha": _parasha_name(ref),
        "number": ref.number,
        "url": f"{torah.parasha_path(ref.sefer, ref.parasha)}?part={ref.number}",
        "recorded": lesson is not None,
        "audio": "",
        "title": "",
        "teacher": "",
        "aliyot": "",
    }
    if lesson is None:
        step["aliyot"] = week.aliyot_for(ref.number, torah.to_title_case)
        return step
    step["audio"] = file_url(lesson.audio) or cdn_url(lesson.audio_url)
    step["title"] = lesson.part_title or ""
    step["teacher"] = str(lesson.teacher) if lesson.teacher else ""
    return step


def _headline(plan: DayPlan, week: Week | None) -> str:
    if plan.kind is DayKind.FINISHED or week is None:
        return "The calendar ends here"
    if plan.kind is DayKind.REVIEW:
        return f"Shabbat: review Parashat {_week_name(week)}"
    if plan.kind is DayKind.REST:
        return plan.reason[0] if plan.reason else "No class today"
    return f"Parashat {_week_name(week)}"


def _week_name(week: Week) -> str:
    """The week's parasha as the site spells it, two joined by a hyphen."""
    return "-".join(torah.to_title_case(slug) for _, slug in week.parashot)


def _week_rows(
    today: datetime.date, week: Week, calendar: Calendar, recordings: _Recordings
) -> list[Context]:
    """Sunday to Shabbat of the week of `today`."""
    sunday = today - datetime.timedelta(days=(today.weekday() + 1) % 7)
    rows: list[Context] = []
    for offset in range(7):
        day = sunday + datetime.timedelta(days=offset)
        plan = daily_parasha_plan(day, calendar)
        if plan.kind is DayKind.LEARN:
            text = " · ".join(
                f"{_parasha_name(ref)} part {ref.number}" for ref in plan.parts
            )
        elif plan.kind is DayKind.REVIEW:
            text = "Review"
        else:
            text = plan.reason[0] if plan.reason else "No class"
        rows.append(
            {
                "weekday": WEEKDAY[offset],
                "date": _day_label(day),
                "text": text,
                "kind": plan.kind.value,
                "today": day == today,
                "past": day < today,
            }
        )
    return rows


def _panel(calendar: Calendar, recordings: _Recordings) -> Context:
    """Everything the page shows for one calendar."""
    today = today_in(calendar)
    plan = daily_parasha_plan(today, calendar)
    week = week_for(today, calendar)

    steps: list[Context] = []
    review: list[Context] = []
    if week is not None:
        steps = [_step(ref, week, recordings) for ref in plan.parts]
        if plan.kind is DayKind.REVIEW:
            review, steps = steps, []
        elif plan.kind is DayKind.REST:
            # A day off shows no parts (a weekday yom tov: "catch up on Shabbat")
            steps = []
    return {
        "calendar": calendar,
        "today": today,
        "headline": _headline(plan, week),
        "plan": plan,
        "kind": plan.kind.value,
        "week": week,
        "steps": steps,
        "review": review,
        # A holiday week has no parasha: no list of days to show
        "rows": _week_rows(today, week, calendar, recordings)
        if week and not week.is_holiday
        else [],
        "next_day": _day_label(plan.next_day) if plan.next_day else "",
    }


def selected_calendar(value: str | None) -> Calendar:
    """The calendar a `?calendar=` value names; anything else is the diaspora's."""
    return "israel" if value == "israel" else "diaspora"


def daily_parasha(request: HttpRequest) -> HttpResponse:
    """Both calendars are in the page, so the switch can change calendar without a
    request; `?calendar=` only chooses the one that is showing first (and is the
    switch's fallback without JavaScript). The page is the same for everyone and
    carries no cookie."""
    selected = selected_calendar(request.GET.get("calendar"))
    recordings = _Recordings()
    panels = [_panel(calendar, recordings) for calendar in CALENDARS]
    for panel in panels:
        panel["selected"] = panel["calendar"] == selected
    context = base_context(request, "Daily Parasha", PATH, wide=True)
    context.update({"panels": panels, "selected": selected})
    return render(request, "web/daily_parasha.html", context)
