"""The connector's personal tools (spec 76): they act only for the learner whose
OAuth token came with the request, and only within the scopes they granted.

- my_today (read:progress): today's learning on their schedules, in their time
  zone; the rest state on שבת and חג.
- my_progress (read:progress): perakim learned, days, streak.
- my_resume_point (read:progress): the class they stopped partway through.
- mark_done (write:progress): mark a perek learned, the same as the button.
- set_reminder (write:reminders): the daily email on or off, and its time. It
  never sends on שבת or יום טוב (the reminder job already skips them).
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.utils import timezone
from pydantic import Field

from tssite.catalog.api import lessons_by_id
from tssite.connector.oauth import READ_PROGRESS, WRITE_PROGRESS, WRITE_REMINDERS
from tssite.connector.results import Json, credit, lesson_item, site_url
from tssite.connector.tools import Tool, ToolError, ToolInput, make_tool
from tssite.progress.api import (
    LearnerSettings,
    latest_unfinished,
    learning_summary,
    mark_learned,
    streak_for,
)
from tssite.reminders.api import can_email
from tssite.schedules.api import (
    DayKind,
    Schedule,
    active_schedules_for,
    local_today,
    paused_days,
    schedule_day,
    track_of,
)


def now() -> datetime.datetime:
    return timezone.now()


class NoInput(ToolInput):
    pass


class MarkDoneInput(ToolInput):
    recording_id: int = Field(
        gt=0,
        description="The class whose perek the learner finished (recording_id from my_today, my_resume_point or search_recordings).",
    )


class ReminderInput(ToolInput):
    enabled: bool = Field(description="Send the daily email (true) or stop it (false).")
    time: datetime.time | None = Field(
        default=None,
        description="When to send it, HH:MM in the learner's own time zone (05:00 to 22:00). Leave out to keep the current time.",
    )


def _settings(user: User) -> LearnerSettings:
    learner, _ = LearnerSettings.objects.get_or_create(user=user)
    return learner


def _own_schedule(user: User) -> Schedule | None:
    return (
        Schedule.objects.personal()
        .filter(owner=user, active=True)
        .order_by("-created_at")
        .first()
    )


def _today(user: User) -> datetime.date:
    schedule = _own_schedule(user)
    zone = schedule.timezone if schedule else _settings(user).timezone
    return local_today(zone, now())


def my_today(user: User, _args: NoInput) -> Json:
    learner = _settings(user)
    moment = now()
    owned = _own_schedule(user)
    blocks: list[Json] = []
    for kept in active_schedules_for(user, owned):
        schedule = kept.schedule
        # A followed schedule's day is the follower's (zone and calendar)
        if kept.followed:
            day, calendar = local_today(learner.timezone, moment), learner.calendar
        else:
            day, calendar = local_today(schedule.timezone, moment), schedule.calendar
        track = track_of(schedule.track)
        units = None if track.calendar_driven else track.units()
        plan = schedule_day(
            schedule, day, list(schedule.schedulepause_set.all()), units, calendar
        )
        block: Json = {
            "schedule": schedule.name or track.name,
            "date": day.isoformat(),
            "state": plan.kind.value,
        }
        if plan.reason:
            block["reason"], block["reason_he"] = plan.reason
        if plan.next_day:
            block["next_day"] = plan.next_day.isoformat()
        if plan.kind in (DayKind.LEARN, DayKind.REVIEW):
            lessons = lessons_by_id(i for s in plan.steps for i in s.recording_ids)
            block["items"] = [
                lesson_item(lessons[s.recording_ids[0]])
                for s in plan.steps
                if s.recording_ids and s.recording_ids[0] in lessons
            ]
        blocks.append(block)
    return {
        "schedules": blocks,
        "url": site_url("/accounts/today/"),
        "credit": credit(),
        "note": ""
        if blocks
        else "No schedule yet: choose one at tanachstudy.com/schedules/.",
    }


def my_progress(user: User, _args: NoInput) -> Json:
    summary = learning_summary(user)
    owned = _own_schedule(user)
    pauses = list(owned.schedulepause_set.all()) if owned else []
    streak = streak_for(user, _today(user), paused_days(pauses))
    return {
        "perakim_learned": summary.perakim,
        "times_marked": summary.completions,
        "learning_days": summary.days,
        "minutes_listened": summary.listened_seconds // 60,
        "streak_days": streak.current,
        "best_streak_days": streak.best,
        "note": "Shabbat and yom tov never break a streak.",
        "url": site_url("/accounts/me/"),
        "credit": credit(),
    }


def my_resume_point(user: User, _args: NoInput) -> Json:
    position = latest_unfinished(user)
    lesson = (
        lessons_by_id([position.recording_id]).get(position.recording_id)
        if position
        else None
    )
    if position is None or lesson is None:
        return {"found": False, "url": site_url("/accounts/today/"), "credit": credit()}
    return {
        "found": True,
        "at_seconds": position.position_seconds,
        "left_seconds": max(0, position.duration_seconds - position.position_seconds),
        "class": lesson_item(lesson, start_seconds=position.position_seconds),
        "credit": credit(),
    }


def mark_done(user: User, args: MarkDoneInput) -> Json:
    learned = mark_learned(user, args.recording_id, _today(user), now())
    if learned is None:
        raise ToolError("no class with that recording_id")
    lesson = lessons_by_id([args.recording_id]).get(args.recording_id)
    return {
        "marked": True,
        "times": learned.times,
        "class": lesson_item(lesson) if lesson else None,
        "credit": credit(),
    }


def set_reminder(user: User, args: ReminderInput) -> Json:
    learner = _settings(user)
    if args.enabled and not can_email(user):
        raise ToolError(
            "the daily email needs an email address Google has verified; set it up at tanachstudy.com/accounts/reminders/"
        )
    if args.time is not None:
        if not datetime.time(5) <= args.time <= datetime.time(22):
            raise ToolError("choose a time between 05:00 and 22:00")
        learner.reminder_time = args.time.replace(second=0, microsecond=0)
    learner.reminder_enabled = args.enabled
    learner.save(update_fields=["reminder_enabled", "reminder_time"])
    return {
        "enabled": learner.reminder_enabled,
        "time": learner.reminder_time.strftime("%H:%M"),
        "timezone": learner.timezone,
        "note": "It never comes on Shabbat or yom tov; on Fridays and before yom tov it comes by noon.",
        "url": site_url("/accounts/reminders/"),
        "credit": credit(),
    }


@dataclass(frozen=True)
class _Personal:
    scope: str
    name: str
    title: str
    description: str
    input: type[ToolInput]
    run: Callable[[User, ToolInput], Json]
    read_only: bool


def _personal[T: ToolInput](
    scope: str,
    name: str,
    title: str,
    description: str,
    input_model: type[T],
    run: Callable[[User, T], Json],
) -> _Personal:
    def call(user: User, args: ToolInput) -> Json:
        assert isinstance(args, input_model)
        return run(user, args)

    return _Personal(
        scope, name, title, description, input_model, call, scope == READ_PROGRESS
    )


PERSONAL = (
    _personal(
        READ_PROGRESS,
        "my_today",
        "My learning today",
        "The signed-in learner's learning for today on their own and followed schedules, in their time zone, with links to each class. On Shabbat and yom tov it says it is a rest day.",
        NoInput,
        my_today,
    ),
    _personal(
        READ_PROGRESS,
        "my_progress",
        "My progress",
        "How much the signed-in learner has learned: perakim, learning days, minutes listened and their streak.",
        NoInput,
        my_progress,
    ),
    _personal(
        READ_PROGRESS,
        "my_resume_point",
        "Where I stopped",
        "The class the signed-in learner stopped partway through, with a link that plays from that minute.",
        NoInput,
        my_resume_point,
    ),
    _personal(
        WRITE_PROGRESS,
        "mark_done",
        "Mark a perek learned",
        "Mark the perek of a class learned for the signed-in learner (like the Mark learned button). Only when the learner says they finished it.",
        MarkDoneInput,
        mark_done,
    ),
    _personal(
        WRITE_REMINDERS,
        "set_reminder",
        "Daily email",
        "Turn the signed-in learner's daily Tanach Study email on or off, and set its time in their time zone.",
        ReminderInput,
        set_reminder,
    ),
)


def personal_tools(user: User, scopes: frozenset[str]) -> tuple[Tool, ...]:
    """The personal tools this learner's token allows, bound to them."""

    def bind(tool: _Personal) -> Tool:
        def run(args: ToolInput) -> Json:
            return tool.run(user, args)

        return make_tool(
            tool.name, tool.title, tool.description, tool.input, run, tool.read_only
        )

    return tuple(bind(t) for t in PERSONAL if t.scope in scopes)
