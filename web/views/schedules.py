"""Schedules: a list of them, and a page for each with today's perek, a
calendar and list of what is coming (`pace` classes a day), and its pauses.

Adding a pause or a schedule needs login, which does not exist yet, so those
forms are shown but cannot be saved (see schedules.js).

A pause is shown with the start and end dates it is stored with. The calendar
hatches the days `SchedulePause.days` gives, which are the days get_classes skips,
so it always agrees with the classes it shows.
"""

import calendar
import datetime
import uuid

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render

from tssite.catalog.api import Lesson, schedule_lesson_count
from tssite.core.files import cdn_url, file_url
from tssite.core.paths import perek_path
from tssite.schedules.api import Schedule, schedule_today

from .common import Context
from .marketing import base_context
from .menu import sign_in_url

LIST_DAYS_BEFORE = 7
LIST_DAYS_AFTER = 30
CALENDAR_MONTHS_AFTER = 2


def _day(d: datetime.date) -> str:
    return f"{d:%a %b} {d.day}"


def _range(first: datetime.date, last: datetime.date) -> str:
    return _day(first) if first == last else f"{_day(first)} – {_day(last)}"


def _label(records: list[Lesson]) -> str:
    """A day's perakim in a phrase: "Yehoshua 3, 4", or "Yehoshua 24 · Shofetim 1"
    when the day crosses a sefer."""
    books: list[tuple[str | None, list[str]]] = []
    for record in records:
        if books and books[-1][0] == record.section_title:
            if books[-1][1][-1] != record.unit:  # the parts of one perek
                books[-1][1].append(record.unit)
        else:
            books.append((record.section_title, [record.unit]))
    return " · ".join(
        f"{title} {', '.join('intro' if u == '0' else u for u in units)}"
        for title, units in books
    )


def _pace(pace: int) -> str:
    return "1 class a day" if pace == 1 else f"{pace} classes a day"


def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + n
    return index // 12, index % 12 + 1


def _month_end(year: int, month: int) -> datetime.date:
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def _audio(record: Lesson) -> str:
    return file_url(record.audio) or cdn_url(record.audio_url)


def _next_up(schedule: Schedule, today: datetime.date) -> tuple[list[Lesson], str]:
    """Today's perakim as (records, label), or a sentence about why there are none."""
    if schedule.start_date > today:
        return [], f"Starts {_day(schedule.start_date)}"
    items = schedule.get_classes(until=today)
    if items and items[-1][0] == today:
        return items[-1][1], _label(items[-1][1])
    return [], "No class today"


# The program's calendar-driven schedules: pages worked out from the date, with
# nothing stored, so they have no follow button or feed of their own
PROGRAM_SCHEDULES: tuple[tuple[str, str, str], ...] = (
    (
        "This week's parasha",
        "/this-week/",
        "The parasha read this Shabbat, its haftara and its classes.",
    ),
    (
        "The daily parasha",
        "/parasha-study/daily/",
        "One part of this week's parasha a day, Sunday to Friday; all six on Shabbat.",
    ),
)


def _row(schedule: Schedule, today: datetime.date, total: int) -> Context:
    _record, text = _next_up(schedule, today)
    done = sum(len(records) for _d, records in schedule.get_classes(until=today))
    return {
        "id": str(schedule.id),
        "name": schedule.name,
        "description": schedule.description,
        "url": f"/schedules/{schedule.id}/",
        "feed_url": f"/feeds/rss/schedule/{schedule.id}",
        "next_up": text,
        "started": schedule.start_date,
        "pace": _pace(schedule.pace),
        "percent": min(100, done * 100 // total) if total else 0,
        "pauses": schedule.schedulepause_set.count(),
    }


def followed_cards(schedules: list[Schedule]) -> list[Context]:
    """The schedules a learner follows, with what each has today, for the
    Today page."""
    today = schedule_today()
    return [
        {
            "name": schedule.name,
            "url": f"/schedules/{schedule.id}/",
            "next_up": _next_up(schedule, today)[1],
        }
        for schedule in schedules
    ]


def schedule_list(request: HttpRequest) -> HttpResponse:
    """The program's official schedules first, then every other schedule.

    The page is cached and the same for everyone: the Follow buttons start as a
    link to sign in, and follows.js turns them into buttons for a signed-in
    learner."""
    today = schedule_today()
    total = schedule_lesson_count()
    official: list[Context] = []
    others: list[Context] = []
    for schedule in Schedule.objects.all():
        (official if schedule.official else others).append(_row(schedule, today, total))
    context = base_context(request, "Schedules", "/schedules/")
    context.update(
        {
            "official": official,
            "schedules": others,
            "programs": [
                {"name": name, "url": url, "description": description}
                for name, url, description in PROGRAM_SCHEDULES
            ],
            "sign_in_url": sign_in_url(),
        }
    )
    return render(request, "web/schedules/list.html", context)


def schedule_detail(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    schedule = get_object_or_404(Schedule, id=schedule_id)
    today = schedule_today()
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
        first, last = pause.days()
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
                records = by_date.get(d)
                if d in paused:
                    kind, text = "paused", "Paused"
                elif records is not None:
                    kind, text = "class", _label(records)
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
                "text": _label(records),
                "today": d == today,
                "past": d < today,
            },
        )
        for d, records in by_date.items()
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

    todays, headline = _next_up(schedule, today)
    context = base_context(
        request, schedule.name, f"/schedules/{schedule.id}/", wide=True
    )
    context.update(
        {
            "schedule": schedule,
            "today": today,
            "headline": headline,
            "today_classes": [
                {
                    "label": _label([record])
                    + (f" (part {record.part})" if record.part else ""),
                    "link": perek_path(record.section, record.unit),
                    "audio": _audio(record),
                }
                for record in todays
            ],
            "pace": _pace(schedule.pace),
            "months": months,
            "rows": rows,
            "window": f"{_day(window_start)} – {_day(window_end)}",
            "pauses": pause_list,
            "classes_so_far": sum(len(r) for d, r in by_date.items() if d <= today),
            "feed_url": f"/feeds/rss/schedule/{schedule.id}",
        }
    )
    return render(request, "web/schedules/detail.html", context)
