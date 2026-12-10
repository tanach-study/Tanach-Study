"""Tools on the learner's own schedule page (spec 24): pause it, add it to a
calendar, and catch up without guilt. All of them are POSTs that redirect back to
/accounts/schedule/ with a short note; only the schedule's owner can use them."""

import datetime
import uuid
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from tssite.progress.api import catch_up_queue, shift_schedule
from tssite.schedules.api import (
    MAX_PAUSE_DAYS,
    PauseError,
    Schedule,
    SchedulePause,
    add_pause,
    clear_feed_token,
    local_today,
    remove_pause,
    set_feed_token,
)

from .common import Context
from .learner import StepView, short_day, step_views
from .private import signed_in_user

NOTES = {
    "paused": "Paused. Your lessons pick up again afterwards.",
    "unpaused": "Pause removed.",
    "shifted": "Done. Your schedule now carries on from where you are; nothing is waiting.",
    "nothing": "Nothing was waiting.",
    "calendar_on": "Your calendar link is ready.",
    "calendar_new": "Your old calendar link has stopped working; use the new one.",
    "calendar_off": "Your calendar link is turned off.",
    "bad_date": "Please choose both dates.",
}
# How many waiting perakim the schedule page lists
WAITING_SHOWN = 20


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock for this page only)."""
    return timezone.now()


def _owned(request: HttpRequest, schedule_id: uuid.UUID) -> Schedule:
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    schedule = Schedule.objects.personal().filter(pk=schedule_id, owner=user).first()
    if schedule is None:
        raise Http404
    return schedule


def _back(note: str, anchor: str) -> HttpResponse:
    return redirect(f"/accounts/schedule/?note={note}#{anchor}")


def _date(raw: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def _span_label(pause: SchedulePause) -> str:
    last = pause.end_date - datetime.timedelta(days=1)
    first = pause.start_date
    if last <= first:
        return short_day(first)
    return f"{short_day(first)} to {short_day(last)}"


@login_required
@require_POST
def pause_add(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    """From the first day through the last day of a pause."""
    schedule = _owned(request, schedule_id)
    first = _date(request.POST.get("first", ""))
    last = _date(request.POST.get("last", "")) or first
    if first is None or last is None:
        return _back("bad_date", "pauses")
    try:
        add_pause(schedule, first, last)
    except PauseError as error:
        return redirect(f"/accounts/schedule/?pause_error={quote(str(error))}#pauses")
    return _back("paused", "pauses")


@login_required
@require_POST
def pause_delete(
    request: HttpRequest, schedule_id: uuid.UUID, pause_id: uuid.UUID
) -> HttpResponse:
    schedule = _owned(request, schedule_id)
    if not remove_pause(schedule, pause_id):
        raise Http404
    return _back("unpaused", "pauses")


@login_required
@require_POST
def calendar_feed(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    """`action=on` makes the link (or keeps it), `new` replaces it, `off` removes it."""
    schedule = _owned(request, schedule_id)
    action = request.POST.get("action", "on")
    if action == "off":
        clear_feed_token(schedule)
        return _back("calendar_off", "calendar")
    if action == "new" and schedule.feed_token is not None:
        set_feed_token(schedule)
        return _back("calendar_new", "calendar")
    if schedule.feed_token is None:
        set_feed_token(schedule)
    return _back("calendar_on", "calendar")


@login_required
@require_POST
def catch_up_shift(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    """ "Shift my schedule instead": pause the missed days so nothing is waiting."""
    schedule = _owned(request, schedule_id)
    user = schedule.owner
    assert user is not None
    today = local_today(schedule.timezone, _now())
    shifted = shift_schedule(user, schedule, today)
    return _back("shifted" if shifted else "nothing", "catch-up")


def tools_context(request: HttpRequest, schedule: Schedule) -> Context:
    """What the pause, calendar and catch-up sections of the schedule page show."""
    user = signed_in_user(request)
    assert user is not None
    today = local_today(schedule.timezone, _now())
    pauses = list(schedule.schedulepause_set.all())
    waiting = catch_up_queue(user, schedule, today)
    shown: list[StepView] = step_views([item.unit for item in waiting[:WAITING_SHOWN]])
    feed = ""
    if schedule.feed_token is not None:
        feed = settings.REMINDER_SITE_URL + reverse(
            "ics_personal", kwargs={"token": schedule.feed_token}
        )
    return {
        "note": NOTES.get(request.GET.get("note", ""), ""),
        "pause_error": request.GET.get("pause_error", "")[:200],
        "pauses": [
            {
                "id": pause.id,
                "label": _span_label(pause),
                "over": pause.end_date <= today,
            }
            for pause in pauses
        ],
        "max_pause_days": MAX_PAUSE_DAYS,
        "waiting_count": len(waiting),
        "waiting": shown,
        "waiting_more": max(0, len(waiting) - len(shown)),
        "feed_url": feed,
        "webcal_url": "webcal://" + feed.split("://", 1)[1] if feed else "",
        "google_url": "https://calendar.google.com/calendar/r?cid="
        + quote("webcal://" + feed.split("://", 1)[1], safe="")
        if feed
        else "",
        "today_iso": today.isoformat(),
    }
