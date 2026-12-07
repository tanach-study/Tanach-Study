"""Catching up without guilt: the perakim that were due and not yet learned.

`catch_up_queue` lists the perakim of a learner's own schedule whose day has
passed (by the learner's local date) and that they have not marked learned
since the schedule began, oldest first. Nothing counts days "behind" and nothing
turns red: the page says "3 perakim waiting".

`shift_schedule` is the other way to be kind to oneself: it pauses the schedule
from the first missed day up to today, so the queue is empty and the schedule
carries on from the first perek that was missed.
"""

import datetime
import zoneinfo
from dataclasses import dataclass

from django.contrib.auth.models import User

from tssite.catalog.api import TrackUnit
from tssite.progress.services import learned_unit_ids_between
from tssite.schedules.api import (
    DayKind,
    Schedule,
    learning_dates,
    pause_through,
    schedule_day,
    track_of,
    valid_timezone,
)


@dataclass(frozen=True)
class Waiting:
    """A perek that was due on `due` and is still to learn."""

    unit: TrackUnit
    due: datetime.date


def _start_of(schedule: Schedule) -> datetime.datetime:
    zone = schedule.timezone if valid_timezone(schedule.timezone) else "UTC"
    return datetime.datetime.combine(
        schedule.start_date, datetime.time.min, tzinfo=zoneinfo.ZoneInfo(zone)
    )


def catch_up_queue(
    user: User, schedule: Schedule, today: datetime.date
) -> list[Waiting]:
    """The perakim due before `today` that the learner has not learned since the
    schedule began, oldest first (none for a track that follows the calendar)."""
    track = track_of(schedule.track)
    if track.calendar_driven or today <= schedule.start_date:
        return []
    units = track.units()
    pauses = list(schedule.schedulepause_set.all())
    plan = schedule_day(schedule, today, pauses, units)
    if plan.kind == DayKind.NOT_STARTED:
        return []
    due = units[: plan.done_before]
    if not due:
        return []
    learned = learned_unit_ids_between(
        user,
        [unit.unit_id for unit in due],
        _start_of(schedule),
        _start_of(schedule) + datetime.timedelta(days=366 * 40),
    )
    per_day = max(1, schedule.per_day)
    days = list(
        learning_dates(schedule.start_date, pauses, today - datetime.timedelta(days=1))
    )
    waiting: list[Waiting] = []
    for index, unit in enumerate(due):
        if unit.unit_id in learned:
            continue
        slot = min(index // per_day, len(days) - 1)
        waiting.append(Waiting(unit, days[slot]))
    return waiting


def shift_schedule(user: User, schedule: Schedule, today: datetime.date) -> bool:
    """Pause the schedule from the day of the first missed perek until `today`, so
    nothing is waiting. False if nothing was."""
    queue = catch_up_queue(user, schedule, today)
    if not queue:
        return False
    pause_through(schedule, queue[0].due, today)
    return True
