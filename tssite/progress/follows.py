"""Which schedules a learner follows.

Plain functions over the models, with no HTTP in them; the views in
web/views/follows.py call these. Every function takes the learner and only ever
touches that learner's rows.
"""

import uuid

from django.contrib.auth.models import User

from tssite.progress.models import ScheduleFollow
from tssite.schedules.api import Schedule


def followed_ids(user: User) -> list[uuid.UUID]:
    """The ids of the schedules the learner follows, oldest follow first."""
    return list(
        ScheduleFollow.objects.filter(user=user).values_list("schedule_id", flat=True)
    )


def followed_schedules(user: User) -> list[Schedule]:
    """The schedules the learner follows, oldest follow first."""
    return [
        follow.schedule
        for follow in ScheduleFollow.objects.filter(user=user).select_related(
            "schedule"
        )
    ]


def set_following(user: User, schedule_id: uuid.UUID, following: bool) -> bool | None:
    """Follow or unfollow a schedule. Returns whether the learner now follows it,
    or None if there is no such schedule. Doing it twice is the same as once."""
    schedule = Schedule.objects.filter(id=schedule_id).first()
    if schedule is None:
        return None
    if following:
        ScheduleFollow.objects.get_or_create(user=user, schedule=schedule)
    else:
        ScheduleFollow.objects.filter(user=user, schedule=schedule).delete()
    return following
