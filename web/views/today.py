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

from django.conf import settings as django_settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from tssite.catalog.api import lessons_by_id
from tssite.content.api import post_for, summaries_for_units
from tssite.core.paths import perek_path
from tssite.library.api import perek_name
from tssite.media.api import videos_for_units
from tssite.progress.api import (
    catch_up_queue,
    latest_unfinished,
    learned_for,
    review_card,
    streak_for,
)
from tssite.schedules.api import (
    DayKind,
    DayPlan,
    MediaPref,
    Schedule,
    active_schedules_for,
    hebrew_date,
    local_today,
    paused_days,
    schedule_day,
    track_of,
    valid_timezone,
)

from .common import Context
from .dedications import today_lines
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

# How many waiting perakim Today lists (the rest are on the Schedule page)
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
    user: User, schedule: Schedule, day: datetime.date
) -> tuple[list[StepView], int]:
    """The perakim due before today and not marked learned since the schedule
    began (spec 24): the first few, oldest first, and how many in all."""
    waiting = catch_up_queue(user, schedule, day)
    shown = step_views([item.unit for item in waiting[:CATCH_UP_SHOWN]])
    return shown, len(waiting)


def _step_cards(
    user: User, steps: list[StepView], *, watch: bool = False
) -> list[Context]:
    first_ids = [s.first_recording_id for s in steps if s.first_recording_id]
    counts = learned_for(user, first_ids)
    summaries = summaries_for_units(s.unit_id for s in steps)
    # A learner who chose Watch gets the confirmed video of each perek instead of
    # the audio; a perek with no confirmed video still plays its audio
    videos = videos_for_units(s.unit_id for s in steps) if watch else {}
    cards: list[Context] = []
    for step in steps:
        learned = counts.get(step.first_recording_id or 0)
        cards.append(
            {
                "step": step,
                "times": learned.times if learned else 0,
                "summaries": summaries.get(step.unit_id, []),
                "videos": videos.get(step.unit_id, [])[:1],
            }
        )
    return cards


def _headline(plan: DayPlan, schedule: Schedule, track_name: str) -> Context:
    if plan.kind == DayKind.REVIEW:
        return {"title": "Review the week", "hebrew": "שבת שלום", "note": plan.note}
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
    track = track_of(schedule.track)
    if track.unit_kind == "parasha-part":
        title = "Today's part" if count == 1 else f"Today's {count} parts"
    elif track.unit_kind == "mishna":
        title = "Today's mishna" if count == 1 else f"Today's {count} mishnayot"
    elif track.unit_kind == "daf":
        title = "Today's daf"
    else:
        title = "Today's perek" if count == 1 else f"Today's {count} perakim"
    return {"title": title, "hebrew": "", "note": plan.note}


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock for this page only)."""
    return timezone.now()


def _block(
    user: User,
    schedule: Schedule,
    day: datetime.date,
    calendar: str,
    *,
    followed: bool,
) -> tuple[Context, set[int]]:
    """One schedule's card on Today, and the recordings it plays."""
    track = track_of(schedule.track)
    units = None if track.calendar_driven else track.units()
    pauses = list(schedule.schedulepause_set.all())
    plan = schedule_day(schedule, day, pauses, units, calendar)
    steps = step_views(list(plan.steps))
    block: Context = {
        "schedule": schedule,
        "followed": followed,
        "track": track,
        "colour": track.colour,
        "plan": plan,
        "kind": plan.kind.value,
        "headline": _headline(
            plan, schedule, schedule.name if followed else track.name
        ),
        "post": post_for(schedule.id, day),
        # Approved sponsorships for this day, perek or sefer (spec 59, D-28)
        "dedications": today_lines(
            schedule, day, [step.unit_id for step in plan.steps], calendar
        )
        if plan.kind == DayKind.LEARN
        else [],
        "cards": _step_cards(
            user, steps, watch=schedule.media_pref == MediaPref.WATCH and not followed
        ),
        "next_day": short_day(plan.next_day) if plan.next_day else None,
        "catch_up": [],
        "behind": 0,
        "more_behind": 0,
        "show_progress": plan.kind != DayKind.NOT_STARTED and not track.calendar_driven,
        "unit_word": "dapim" if track.unit_kind == "daf" else "perakim",
    }
    if units is not None and not followed:
        catch_up, behind = _catch_up(user, schedule, day)
        block.update(
            {
                "catch_up": catch_up,
                "behind": behind,
                "more_behind": max(0, behind - len(catch_up)),
            }
        )
    return block, {listen.recording_id for s in steps for listen in s.listens}


def _review_card(user: User, day: datetime.date) -> Context | None:
    """'Quick review: 3 cards from Shofetim 6' (spec 62), at most five cards;
    None on שבת and יום טוב (no prompt) or while REVIEW_ENABLED is off."""
    due = review_card(user, day)
    if not due:
        return None
    return {
        "cards": sum(len(r.cards) for r in due),
        "where": " and ".join(r.title for r in due),
    }


@login_required
@require_GET
def today(request: HttpRequest) -> HttpResponse:
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    now = _now()
    settings = learner_settings(user)
    schedule = active_schedule(user)
    zone = schedule.timezone if schedule else settings.timezone
    day = local_today(zone, now)
    pauses = list(schedule.schedulepause_set.all()) if schedule else []
    kept = active_schedules_for(user, schedule)
    context: Context = {
        "page_title": "Today",
        "whatsapp_group_url": django_settings.WHATSAPP_GROUP_URL,
        "streak": streak_chip(streak_for(user, day, paused_days(pauses))),
        "greeting": _greeting(user, now, zone),
        "date": long_day(day),
        "hebrew_date": hebrew_date(day),
        "schedule": schedule,
        "has_schedules": bool(kept),
        "review": _review_card(user, day),
    }
    if not kept:
        context["continue"] = _continue_card(user, set())
        return render_learner(request, "learner/today.html", context, "today")

    blocks: list[Context] = []
    today_ids: set[int] = set()
    for item in kept:
        # A followed schedule's "today" is the follower's: their time zone and
        # their calendar (one day of yom tov in Israel)
        if item.followed:
            item_day = local_today(settings.timezone, now)
            calendar = settings.calendar
        else:
            item_day, calendar = day, item.schedule.calendar
        block, ids = _block(
            user, item.schedule, item_day, calendar, followed=item.followed
        )
        blocks.append(block)
        today_ids |= ids
    context.update(
        {
            "blocks": blocks,
            "continue": _continue_card(user, today_ids),
            "reminder_on": settings.reminder_enabled,
            "all_finished": all(b["kind"] == "finished" for b in blocks),
        }
    )
    return render_learner(request, "learner/today.html", context, "today")
