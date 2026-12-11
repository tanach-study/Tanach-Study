"""Saving and reading what a learner has learned.

Plain functions over the models, with no HTTP in them; the views in
web/views/progress.py call these. Every function takes the learner and only
ever touches that learner's rows. Adapted from Jesse's `tssite.progress`
(PR #275).
"""

import datetime
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, F, Max

from tssite.media.api import Recording
from tssite.progress.models import LearningDay, UnitCompletion

# The most recordings one request may ask about (a perek page has a handful).
MAX_RECORDINGS_PER_REQUEST = 50


@dataclass(frozen=True)
class Learned:
    """How many times the learner marked a recording's perek (unit) learned."""

    times: int
    last: datetime.datetime | None


def _record_day(user: User, day: datetime.date, learned: int = 0) -> None:
    """Add to the learner's row for `day`, creating it if needed."""
    row, created = LearningDay.objects.get_or_create(
        user=user, day=day, defaults={"units_learned": learned}
    )
    if not created and learned:
        LearningDay.objects.filter(pk=row.pk).update(
            units_learned=F("units_learned") + learned
        )


def _unit_of(recording_ids: list[int]) -> dict[int, int]:
    """The unit (perek) of each recording."""
    return dict(
        Recording.objects.filter(pk__in=recording_ids).values_list("pk", "part__unit")
    )


def learned_for(user: User, recording_ids: list[int]) -> dict[int, Learned]:
    """How many times the learner learned the perek of each recording."""
    units = _unit_of(recording_ids[:MAX_RECORDINGS_PER_REQUEST])
    counts = {
        row["unit"]: Learned(times=row["times"], last=row["last"])
        for row in UnitCompletion.objects.filter(user=user, unit__in=units.values())
        .values("unit")
        .annotate(times=Count("id"), last=Max("completed_at"))
    }
    return {
        recording: counts.get(unit, Learned(times=0, last=None))
        for recording, unit in units.items()
    }


def mark_learned(
    user: User, recording_id: int, day: datetime.date, now: datetime.datetime
) -> Learned | None:
    """Mark the perek of a recording learned (once more). None if there is no
    such recording."""
    unit_id = _unit_of([recording_id]).get(recording_id)
    if unit_id is None:
        return None
    with transaction.atomic():
        UnitCompletion.objects.create(
            user=user, unit_id=unit_id, recording_id=recording_id, completed_at=now
        )
        _record_day(user, day, learned=1)
    return learned_for(user, [recording_id])[recording_id]


def undo_learned(user: User, recording_id: int) -> Learned | None:
    """Take back the learner's latest "learned" of this recording's perek."""
    unit_id = _unit_of([recording_id]).get(recording_id)
    if unit_id is None:
        return None
    with transaction.atomic():
        latest = (
            UnitCompletion.objects.filter(user=user, unit_id=unit_id)
            .order_by("-completed_at", "-id")
            .first()
        )
        if latest is not None:
            latest.delete()
    return learned_for(user, [recording_id])[recording_id]
