"""Pausing a schedule (a vacation, a busy week) and the secret of its calendar feed.

A pause is stored the way `learning_dates` has always read it: `start_date` is
the first paused day and `end_date` the day the class *resumes*, so it skips
`end_date - start_date` days (at least one). The learner thinks in "from the
10th through the 16th"; `add_pause` takes that and stores the 17th. Shabbat and
yom tov inside a pause are skipped anyway, so a pause that ends on Shabbat
resumes on Sunday.
"""

import datetime
import uuid

from django.db import transaction

from tssite.schedules.models import Schedule, SchedulePause

MAX_PAUSE_DAYS = 60


class PauseError(ValueError):
    """Why a pause was refused, in words for the learner."""


def _span(pause: SchedulePause) -> tuple[datetime.date, datetime.date]:
    """(first paused day, first day back) as `learning_dates` reads a pause."""
    return pause.start_date, pause.start_date + datetime.timedelta(
        days=max(1, (pause.end_date - pause.start_date).days)
    )


def add_pause(
    schedule: Schedule, first: datetime.date, last: datetime.date
) -> SchedulePause:
    """Pause from `first` through `last` (both days included).

    Raises PauseError if it ends before it starts, is longer than 60 days,
    starts before the schedule does, or overlaps a pause the schedule has."""
    if last < first:
        raise PauseError("The pause can't end before it starts.")
    if (last - first).days + 1 > MAX_PAUSE_DAYS:
        raise PauseError(f"A pause can be at most {MAX_PAUSE_DAYS} days.")
    if last < schedule.start_date:
        raise PauseError("That is before your schedule starts.")
    back = last + datetime.timedelta(days=1)
    for existing in schedule.schedulepause_set.all():
        begins, resumes = _span(existing)
        if first < resumes and begins < back:
            raise PauseError("That overlaps a pause you already have.")
    return SchedulePause.objects.create(
        schedule=schedule, start_date=first, end_date=back
    )


def remove_pause(schedule: Schedule, pause_id: uuid.UUID) -> bool:
    """Take a pause off the schedule (the lessons come back); False if it has none."""
    deleted, _ = SchedulePause.objects.filter(schedule=schedule, id=pause_id).delete()
    return deleted > 0


def pause_through(
    schedule: Schedule, first: datetime.date, back: datetime.date
) -> SchedulePause:
    """Pause every day from `first` until the class resumes on `back`, folding in
    any pause it touches (used by "shift my schedule", which has no 60-day cap)."""
    with transaction.atomic():
        begin, resume = first, back
        for existing in schedule.schedulepause_set.all():
            begins, resumes = _span(existing)
            if begin <= resumes and begins <= resume:
                begin, resume = min(begin, begins), max(resume, resumes)
                existing.delete()
        return SchedulePause.objects.create(
            schedule=schedule, start_date=begin, end_date=resume
        )


def set_feed_token(schedule: Schedule) -> uuid.UUID:
    """Turn the schedule's calendar feed on, or replace its secret (the old link
    stops working at once)."""
    token = uuid.uuid4()
    Schedule.objects.filter(pk=schedule.pk).update(feed_token=token)
    schedule.feed_token = token
    return token


def clear_feed_token(schedule: Schedule) -> None:
    """Turn the calendar feed off."""
    Schedule.objects.filter(pk=schedule.pk).update(feed_token=None)
    schedule.feed_token = None


def schedule_for_feed_token(token: uuid.UUID) -> Schedule | None:
    return Schedule.objects.personal().filter(feed_token=token, active=True).first()
