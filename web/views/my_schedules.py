"""A learner's own schedules, under /accounts/schedules/.

A learner builds a schedule from recordings in the order they choose: they add a
class from its page (the perek page links to /accounts/schedules/add/), move it
up or down, or remove it, and pick a pace, a start date and the days with no
class. The schedule is an ordinary `Schedule` with an owner, so it walks through
the days the way every schedule does (`Schedule.get_classes`), shows today's
class on Today, and has the same RSS feed.

Every change is a plain form POST that redirects back (no script needed, and the
buttons are big enough for a phone). These pages are under /accounts/, so they
are never cached.
"""

import datetime
import uuid

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from tssite.catalog.api import Lesson, lessons, with_nodes
from tssite.media.api import Recording
from tssite.schedules.api import (
    DEFAULT_SKIP,
    Schedule,
    ScheduleItem,
    schedule_today,
)

from .common import Context
from .marketing import chrome
from .tanach import teacher_name

LIST_DAYS_AHEAD = 14
MAX_PACE = 10
MAX_ITEMS = 2000
NAME_LENGTH = 256


def _user(request: HttpRequest) -> User:
    user = request.user
    if not isinstance(user, User):
        raise PermissionDenied
    return user


def _day(d: datetime.date) -> str:
    return f"{d:%a %b} {d.day}"


def lesson_label(lesson: Lesson) -> str:
    """A class in a phrase: "Yehoshua 3", "Bereshit 1, part 2"."""
    label = f"{lesson.section_title or lesson.section} {lesson.unit}"
    if lesson.unit == "0":
        label = f"{lesson.section_title or lesson.section}: introduction"
    if lesson.part:
        label = f"{label}, part {lesson.part}"
    return label


def _lesson_card(lesson: Lesson) -> Context:
    return {
        "label": lesson_label(lesson),
        "title": lesson.unit_title or "",
        "teacher": teacher_name(lesson.teacher),
        "url": lesson.get_location(),
    }


def todays_classes(user: User, day: datetime.date) -> list[Context]:
    """Today's classes in each of the learner's own schedules, for Today."""
    cards: list[Context] = []
    for schedule in Schedule.objects.filter(owner=user).order_by("name"):
        days = schedule.get_classes(until=day)
        classes = days[-1][1] if days and days[-1][0] == day else []
        if schedule.start_date > day:
            note = f"Starts {_day(schedule.start_date)}"
        elif classes:
            note = ""
        elif ScheduleItem.objects.filter(schedule=schedule).count() <= sum(
            len(c) for _d, c in days
        ):
            note = "Finished"
        else:
            note = "No class today"
        cards.append(
            {
                "name": schedule.name,
                "url": f"/accounts/schedules/{schedule.id}/",
                "classes": [_lesson_card(lesson) for lesson in classes],
                "note": note,
            }
        )
    return cards


def _settings_from(
    request: HttpRequest,
) -> tuple[str, int, datetime.date, str, str] | str:
    """(name, pace, start, calendar, skip_days) from the form, or what is wrong."""
    name = request.POST.get("name", "").strip()[:NAME_LENGTH]
    if not name:
        return "Give the schedule a name."
    try:
        pace = int(request.POST.get("pace", "1"))
    except ValueError:
        return "Choose how many classes a day."
    if not 1 <= pace <= MAX_PACE:
        return f"Choose between 1 and {MAX_PACE} classes a day."
    try:
        start = datetime.date.fromisoformat(request.POST.get("start_date", ""))
    except ValueError:
        return "Choose a start date."
    calendar = "israel" if request.POST.get("calendar") == "israel" else "diaspora"
    skip = ",".join(DEFAULT_SKIP) if request.POST.get("skip") == "holidays" else ""
    return name, pace, start, calendar, skip


def _schedule_form(schedule: Schedule | None) -> Context:
    if schedule is None:
        return {
            "name": "",
            "pace": 1,
            "start_date": schedule_today().isoformat(),
            "calendar": "diaspora",
            "skip_holidays": True,
        }
    return {
        "name": schedule.name,
        "pace": schedule.pace,
        "start_date": schedule.start_date.isoformat(),
        "calendar": schedule.calendar,
        "skip_holidays": bool(schedule.skip_days),
    }


def _render_list(request: HttpRequest, user: User, error: str = "") -> HttpResponse:
    today = schedule_today()
    rows: list[Context] = []
    for schedule in Schedule.objects.filter(owner=user).order_by("name"):
        count = ScheduleItem.objects.filter(schedule=schedule).count()
        rows.append(
            {
                "name": schedule.name,
                "url": f"/accounts/schedules/{schedule.id}/",
                "count": count,
                "pace": schedule.pace,
                "started": schedule.start_date <= today,
                "start": _day(schedule.start_date),
            }
        )
    context: Context = chrome(request)
    context.update(
        {
            "page_title": "My schedules — Tanach Study",
            "schedules": rows,
            "form": _schedule_form(None),
            "error": error,
            "max_pace": MAX_PACE,
        }
    )
    return render(request, "accounts/schedules.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def schedule_list(request: HttpRequest) -> HttpResponse:
    """GET: the learner's schedules and a form for a new one. POST: make it."""
    user = _user(request)
    if request.method == "GET":
        return _render_list(request, user)
    settings = _settings_from(request)
    if isinstance(settings, str):
        return _render_list(request, user, settings)
    name, pace, start, calendar, skip = settings
    schedule = Schedule.objects.create(
        owner=user,
        name=name,
        pace=pace,
        start_date=start,
        calendar=calendar,
        skip_days=skip,
    )
    return redirect(f"/accounts/schedules/{schedule.id}/")


def _ordered(schedule: Schedule) -> list[ScheduleItem]:
    return list(
        ScheduleItem.objects.filter(schedule=schedule).order_by("position", "id")
    )


def _renumber(items: list[ScheduleItem]) -> None:
    for index, item in enumerate(items):
        item.position = index
    ScheduleItem.objects.bulk_update(items, ["position"])


def _apply(schedule: Schedule, request: HttpRequest) -> str:
    """Carry out the form's action on the schedule; what went wrong, or ""."""
    action = request.POST.get("action", "")
    if action == "settings":
        settings = _settings_from(request)
        if isinstance(settings, str):
            return settings
        name, pace, start, calendar, skip = settings
        schedule.name, schedule.pace, schedule.start_date = name, pace, start
        schedule.calendar, schedule.skip_days = calendar, skip
        schedule.save()
        return ""
    if action in ("up", "down", "remove", "top"):
        try:
            item_id = int(request.POST.get("item", ""))
        except ValueError:
            return "That class is not in this schedule."
        with transaction.atomic():
            items = _ordered(schedule)
            index = next((i for i, item in enumerate(items) if item.id == item_id), -1)
            if index < 0:
                return "That class is not in this schedule."
            if action == "remove":
                items.pop(index).delete()
            elif action == "up" and index > 0:
                items[index - 1], items[index] = items[index], items[index - 1]
            elif action == "down" and index < len(items) - 1:
                items[index + 1], items[index] = items[index], items[index + 1]
            elif action == "top":
                items.insert(0, items.pop(index))
            _renumber(items)
        return ""
    return "Unknown action."


@login_required
@require_http_methods(["GET", "POST"])
def schedule_detail(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    """The learner's schedule: its classes in order with buttons to move and
    remove them, its settings, and the days ahead."""
    user = _user(request)
    schedule = get_object_or_404(Schedule, id=schedule_id, owner=user)
    error = ""
    if request.method == "POST":
        if request.POST.get("action") == "delete":
            schedule.delete()
            return redirect("/accounts/schedules/")
        error = _apply(schedule, request)
        if not error:
            anchor = request.POST.get("anchor", "")
            return HttpResponseRedirect(
                f"/accounts/schedules/{schedule.id}/"
                + (f"#{anchor}" if anchor.isalnum() else "")
            )

    today = schedule_today()
    items = _ordered(schedule)
    found = lessons(
        with_nodes(Recording.objects.filter(id__in=[i.recording_id for i in items]))
    )
    by_id = {lesson.id: lesson for lesson in found}
    # Which day each class falls on: the days through the last class
    horizon = today + datetime.timedelta(days=max(LIST_DAYS_AHEAD, 1))
    days = schedule.get_classes(until=max(horizon, schedule.start_date))
    when: list[datetime.date] = [d for d, classes in days for _c in classes]
    rows: list[Context] = []
    for index, item in enumerate(items):
        lesson = by_id.get(item.recording_id)
        if lesson is None:
            continue
        day = when[index] if index < len(when) else None
        row = _lesson_card(lesson)
        row.update(
            {
                "id": item.id,
                "number": index + 1,
                "first": index == 0,
                "last": index == len(items) - 1,
                "day": _day(day) if day else "",
                "today": day == today,
                "past": day is not None and day < today,
            }
        )
        rows.append(row)

    todays = [r for r in rows if r["today"]]
    context: Context = chrome(request)
    context.update(
        {
            "page_title": f"{schedule.name} — Tanach Study",
            "schedule": schedule,
            "rows": rows,
            "todays": todays,
            "form": _schedule_form(schedule),
            "error": error,
            "max_pace": MAX_PACE,
            "feed_url": f"/feeds/rss/schedule/{schedule.id}",
            "starts": _day(schedule.start_date),
            "started": schedule.start_date <= today,
        }
    )
    return render(request, "accounts/schedule.html", context)


def _recordings_from(values: list[str]) -> list[Lesson]:
    ids: list[int] = []
    for value in values:
        try:
            ids.append(int(value))
        except ValueError:
            continue
    found = lessons(
        with_nodes(
            Recording.objects.filter(id__in=ids[:50]).exclude(
                part__unit__book__group__corpus__key="talmud"
            )
        )
    )
    by_id = {lesson.id: lesson for lesson in found}
    return [by_id[i] for i in dict.fromkeys(ids) if i in by_id]


@login_required
@require_http_methods(["GET", "POST"])
def add(request: HttpRequest) -> HttpResponse:
    """Add classes (?recording=ID, repeated) to one of the learner's schedules,
    or to a new one. GET asks which schedule; POST adds them at the end."""
    user = _user(request)
    # The page offers the classes in the address; the learner ticks which to add
    classes = _recordings_from(request.GET.getlist("recording"))
    chosen = _recordings_from(request.POST.getlist("recording"))
    schedules = list(Schedule.objects.filter(owner=user).order_by("name"))
    error = ""
    if request.method == "POST":
        if not chosen:
            error = "Choose a class to add."
        else:
            choice = request.POST.get("schedule", "")
            schedule: Schedule | None = next(
                (s for s in schedules if str(s.id) == choice), None
            )
            if schedule is None and choice == "new":
                name = request.POST.get("name", "").strip()[:NAME_LENGTH]
                schedule = Schedule.objects.create(
                    owner=user,
                    name=name or "My schedule",
                    start_date=schedule_today(),
                    skip_days=",".join(DEFAULT_SKIP),
                )
            if schedule is None:
                error = "Choose a schedule."
            else:
                with transaction.atomic():
                    count = ScheduleItem.objects.filter(schedule=schedule).count()
                    if count + len(chosen) > MAX_ITEMS:
                        error = f"A schedule holds at most {MAX_ITEMS} classes."
                    else:
                        top = ScheduleItem.objects.filter(schedule=schedule).aggregate(
                            top=Max("position")
                        )["top"]
                        start = 0 if top is None else int(top) + 1
                        ScheduleItem.objects.bulk_create(
                            ScheduleItem(
                                schedule=schedule,
                                recording_id=lesson.id,
                                position=start + n,
                            )
                            for n, lesson in enumerate(chosen)
                        )
                if not error:
                    return redirect(f"/accounts/schedules/{schedule.id}/#end")
    context: Context = chrome(request)
    context.update(
        {
            "page_title": "Add to my schedule — Tanach Study",
            "classes": [dict(_lesson_card(lesson), id=lesson.id) for lesson in classes],
            "schedules": [{"id": str(s.id), "name": s.name} for s in schedules],
            "query": request.GET.urlencode(),
            "error": error,
        }
    )
    return render(request, "accounts/schedule_add.html", context)
