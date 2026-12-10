"""Featured schedules anyone can follow, and the schedules a learner keeps."""

import uuid
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db.models import QuerySet

from tssite.schedules.models import Schedule, ScheduleFollow
from tssite.schedules.tracks import get_program, get_track


def featured_schedules() -> QuerySet[Schedule]:
    """The official schedules (owner None, is_featured), in the order they are
    listed."""
    return (
        Schedule.objects.public()
        .filter(is_featured=True, active=True)
        .order_by("created_at", "name")
    )


def featured_by_slug(slug: str) -> Schedule | None:
    return Schedule.objects.public().filter(slug=slug).exclude(slug="").first()


def follow(user: User, schedule_id: uuid.UUID) -> Schedule | None:
    """Follow a featured schedule (again); None if there is no such schedule."""
    schedule = featured_schedules().filter(id=schedule_id).first()
    if schedule is None:
        return None
    ScheduleFollow.objects.update_or_create(
        user=user, schedule=schedule, defaults={"active": True}
    )
    return schedule


def unfollow(user: User, schedule_id: uuid.UUID) -> bool:
    """Stop following; True if they were following it."""
    return (
        ScheduleFollow.objects.filter(
            user=user, schedule_id=schedule_id, active=True
        ).update(active=False)
        > 0
    )


def followed_ids(user: User) -> list[uuid.UUID]:
    return list(
        ScheduleFollow.objects.filter(
            user=user, active=True, schedule__active=True
        ).values_list("schedule_id", flat=True)
    )


@dataclass(frozen=True)
class KeptSchedule:
    """A schedule on a learner's Today: their own, or one they follow."""

    schedule: Schedule
    followed: bool


def _order(schedule: Schedule) -> int:
    track = get_track(schedule.track)
    return get_program(track.program).order if track else 0


def active_schedules_for(user: User, owned: Schedule | None) -> list[KeptSchedule]:
    """The learner's own schedule and the featured ones they follow, in the
    order Today lists them: Nach first, then parasha, mishna, daf."""
    kept = [KeptSchedule(owned, False)] if owned is not None else []
    follows = (
        ScheduleFollow.objects.filter(user=user, active=True, schedule__active=True)
        .select_related("schedule")
        .order_by("created_at")
    )
    kept += [KeptSchedule(f.schedule, True) for f in follows]
    return sorted(kept, key=lambda k: (_order(k.schedule), k.followed))
