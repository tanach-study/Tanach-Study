"""Today: the page a learner lands on after signing in (/accounts/today/).

It answers "what do I learn now?" from their schedule (`schedule_day`): today's
perek with a player right on the page (one tap to play; progress.js remembers
the place) and "Mark learned"; on Shabbat or yom tov a rest-day card with the
next perek; before the start and after the end, what comes next. Above it, the
recording they stopped partway through; below, perakim from earlier days of the
schedule they have not marked learned yet.
"""

import datetime
import zoneinfo

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from tssite.catalog.api import TrackUnit, lessons_by_id
from tssite.core.paths import perek_path
from tssite.library.api import perek_name
from tssite.progress.api import (
    latest_unfinished,
    learned_for,
    learned_unit_ids,
    streak_for,
)
from tssite.schedules.api import (
    DayKind,
    DayPlan,
    Schedule,
    hebrew_date,
    local_today,
    paused_days,
    schedule_day,
    track_of,
    valid_timezone,
)

from .common import Context
from .learner import (
    StepView,
    active_schedule,
    learner_settings,
    long_day,
    render_learner,
    short_day,
    step_views,
)
from .me import streak_chip
from .private import signed_in_user

# How far back "catch up" looks, and how many it lists
CATCH_UP_WINDOW = 14
CATCH_UP_SHOWN = 3


def _clock(seconds: int) -> str:
    minutes, secs = divmod(max(0, seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def _greeting(user: User, now: datetime.datetime, zone: str) -> str:
    local = now.astimezone(zoneinfo.ZoneInfo(zone)) if valid_timezone(zone) else now
    hour = local.hour
    part = (
        "Good morning"
        if hour < 12
        else "Good afternoon"
        if hour < 18
        else "Good evening"
    )
    return f"{part}, {user.first_name or user.get_username()}"


def _continue_card(user: User, today_ids: set[int]) -> Context | None:
    """The recording the learner stopped partway through, if it is not one of
    today's (those players offer to resume themselves)."""
    position = latest_unfinished(user)
    if position is None or position.recording_id in today_ids:
        return None
    lesson = lessons_by_id([position.recording_id]).get(position.recording_id)
    if lesson is None:
        return None
    return {
        "label": f"{lesson.section_title or lesson.section} {lesson.unit}",
        "hebrew": perek_name(lesson.section, lesson.unit),
        "url": perek_path(lesson.section, lesson.unit),
        "at": _clock(position.position_seconds),
        "left": _clock(max(0, position.duration_seconds - position.position_seconds)),
    }


def _catch_up(
    user: User, units: list[TrackUnit], plan: DayPlan
) -> tuple[list[StepView], int]:
    """Perakim from the last two weeks of the schedule not marked learned yet:
    the first few, and how many in all."""
    earlier = units[max(0, plan.done_before - CATCH_UP_WINDOW) : plan.done_before]
    learned = learned_unit_ids(user, [unit.unit_id for unit in earlier])
    missing = [unit for unit in earlier if unit.unit_id not in learned]
    return step_views(missing[:CATCH_UP_SHOWN]), len(missing)


def _step_cards(user: User, steps: list[StepView]) -> list[Context]:
    first_ids = [s.first_recording_id for s in steps if s.first_recording_id]
    counts = learned_for(user, first_ids)
    cards: list[Context] = []
    for step in steps:
        learned = counts.get(step.first_recording_id or 0)
        cards.append(
            {
                "step": step,
                "times": learned.times if learned else 0,
            }
        )
    return cards


def _headline(plan: DayPlan, schedule: Schedule, track_name: str) -> Context:
    if plan.kind == DayKind.REST and plan.reason:
        english, hebrew = plan.reason
        wish = (
            "Shabbat Shalom"
            if english == "Shabbat"
            else ("Enjoy the break" if english == "Paused" else "Chag Sameach")
        )
        return {"title": wish, "hebrew": hebrew, "note": f"No class today: {english}."}
    if plan.kind == DayKind.NOT_STARTED and plan.next_day:
        return {
            "title": "Your schedule is ready",
            "hebrew": "",
            "note": f"{track_name} starts {long_day(plan.next_day)}.",
        }
    if plan.kind == DayKind.FINISHED:
        return {
            "title": "Mazal tov!",
            "hebrew": "מזל טוב",
            "note": f"You have reached the end of {track_name}.",
        }
    count = len(plan.steps)
    return {
        "title": "Today's perek" if count == 1 else f"Today's {count} perakim",
        "hebrew": "",
        "note": "",
    }


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock for this page only)."""
    return timezone.now()


@login_required
@require_GET
def today(request: HttpRequest) -> HttpResponse:
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    now = _now()
    schedule = active_schedule(user)
    zone = schedule.timezone if schedule else learner_settings(user).timezone
    day = local_today(zone, now)
    pauses = list(schedule.schedulepause_set.all()) if schedule else []
    context: Context = {
        "page_title": "Today",
        "streak": streak_chip(streak_for(user, day, paused_days(pauses))),
        "greeting": _greeting(user, now, zone),
        "date": long_day(day),
        "hebrew_date": hebrew_date(day),
        "schedule": schedule,
    }
    if schedule is None:
        context["continue"] = _continue_card(user, set())
        return render_learner(request, "learner/today.html", context, "today")

    track = track_of(schedule.track)
    units = track.units()
    plan = schedule_day(schedule, day, pauses, units)
    steps = step_views(list(plan.steps))
    today_ids = {listen.recording_id for s in steps for listen in s.listens}
    catch_up, behind = _catch_up(user, units, plan)
    context.update(
        {
            "track": track,
            "plan": plan,
            "kind": plan.kind.value,
            "headline": _headline(plan, schedule, track.name),
            "cards": _step_cards(user, steps),
            "next_day": short_day(plan.next_day) if plan.next_day else None,
            "continue": _continue_card(user, today_ids),
            "catch_up": catch_up,
            "behind": behind,
            "more_behind": max(0, behind - len(catch_up)),
            "reminder_on": learner_settings(user).reminder_enabled,
        }
    )
    return render_learner(request, "learner/today.html", context, "today")
