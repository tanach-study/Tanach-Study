"""The daily parasha: this week's parasha in six parts, Sunday to Friday, with
Shabbat for review (rule and edge cases in `tssite.schedules.parasha`).

Two pages, one for the diaspora calendar and one for Israel's (the two differ
on yom tov, and on the weeks around it). A day's class is released at 05:00 New
York time without daylight saving, i.e. at a fixed UTC-4 offset (09:00 UTC), for
everyone; the calendar is chosen by the page, not by the offset. There are no
per-user time zones yet (the page is public and cached): `RELEASE_UTC_OFFSET`
is the default a user setting would override. The page reads the
database (the recordings), so it is a `db_page`: CloudFront may show a visitor
yesterday's page for the first minutes after midnight.
"""

import datetime

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from tssite.catalog.api import Lesson, torah
from tssite.core.files import cdn_url, file_url
from tssite.schedules.api import (
    DayKind,
    DayPlan,
    PartRef,
    Week,
    daily_parasha_plan,
    week_for,
    weeks_credit,
)

from .common import Context
from .marketing import base_context

PATH = {"diaspora": "/parasha-study/daily/", "israel": "/parasha-study/daily/israel/"}
# Local time is UTC-4 all year; a day begins at 05:00 local, which is 09:00 UTC
RELEASE_UTC_OFFSET = datetime.timedelta(hours=-4)
RELEASE_HOUR = 5
WEEKDAY = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Shabbat")


def today_in(
    calendar: str = "diaspora",
    now: datetime.datetime | None = None,
    utc_offset: datetime.timedelta = RELEASE_UTC_OFFSET,
) -> datetime.date:
    """The day whose class is out now: the local day, starting at 05:00.

    `calendar` does not change the day, only which holidays apply."""
    moment = now or datetime.datetime.now(datetime.UTC)
    local = moment.astimezone(datetime.timezone(utc_offset))
    return (local - datetime.timedelta(hours=RELEASE_HOUR)).date()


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
        step["aliyot"] = week.aliyot_for(ref.number)
        return step
    step["audio"] = file_url(lesson.audio) or cdn_url(lesson.audio_url)
    step["title"] = lesson.part_title or ""
    step["teacher"] = str(lesson.teacher) if lesson.teacher else ""
    return step


def _headline(plan: DayPlan, week: Week | None) -> str:
    if plan.kind is DayKind.FINISHED or week is None:
        return "The calendar ends here"
    if plan.kind is DayKind.REVIEW:
        return f"Shabbat: review Parashat {week.name_en}"
    if plan.kind is DayKind.REST:
        return plan.reason[0] if plan.reason else "No class today"
    return f"Parashat {week.name_en}"


def _week_rows(
    today: datetime.date, week: Week, calendar: str, recordings: _Recordings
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
            text = "Review the six parts"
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


def daily_parasha(request: HttpRequest, calendar: str = "diaspora") -> HttpResponse:
    today = today_in(calendar)
    plan = daily_parasha_plan(today, calendar)
    week = week_for(today, calendar)
    recordings = _Recordings()

    steps: list[Context] = []
    review: list[Context] = []
    if week is not None:
        steps = [_step(ref, week, recordings) for ref in plan.parts]
        if plan.kind is DayKind.REVIEW:
            review, steps = steps, []
        elif plan.kind is DayKind.REST:
            # A day off shows no parts (a weekday yom tov: "catch up on Shabbat")
            steps = []

    context = base_context(request, "Daily Parasha", PATH[calendar], wide=True)
    context.update(
        {
            "calendar": calendar,
            "today": today,
            "headline": _headline(plan, week),
            "plan": plan,
            "kind": plan.kind.value,
            "week": week,
            "steps": steps,
            "review": review,
            "rows": _week_rows(today, week, calendar, recordings) if week else [],
            "next_day": _day_label(plan.next_day) if plan.next_day else "",
            "other_url": PATH["israel" if calendar == "diaspora" else "diaspora"],
            "other_name": "Israel" if calendar == "diaspora" else "outside Israel",
            "credit": weeks_credit(),
        }
    )
    return render(request, "web/daily_parasha.html", context)


def daily_parasha_israel(request: HttpRequest) -> HttpResponse:
    return daily_parasha(request, "israel")
