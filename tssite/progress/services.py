"""Saving and reading what a learner has learned.

Plain functions over the models, with no HTTP in them; the views in
web/views/progress.py call these. Every function takes the learner and only
ever touches that learner's rows.
"""

import datetime
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, F, Max

from tssite.media.api import Recording
from tssite.progress.models import LearningDay, RecordingPosition, UnitCompletion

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


# --- where the learner stopped in a recording ---------------------------------

# A recording this far heard, or with this little left, counts as finished, so the
# "continue" card does not offer its last few seconds
FINISHED_FRACTION = 0.95
FINISHED_SECONDS_LEFT = 20
# Too early to be worth resuming: a place this near the start (a learner who
# chose "Start over", or who stopped in the first seconds) forgets the old one
MIN_SECONDS = 10


@dataclass(frozen=True)
class Position:
    recording_id: int
    position_seconds: int
    duration_seconds: int
    updated_at: datetime.datetime | None = None

    @property
    def seconds_left(self) -> int:
        return max(0, self.duration_seconds - self.position_seconds)


def is_finished(position_seconds: int, duration_seconds: int) -> bool:
    return duration_seconds > 0 and (
        position_seconds >= duration_seconds * FINISHED_FRACTION
        or duration_seconds - position_seconds <= FINISHED_SECONDS_LEFT
    )


def save_position(
    user: User, recording_id: int, position_seconds: int, duration_seconds: int
) -> bool:
    """Remember where `user` is in a recording; a finished one is forgotten.

    Returns False when the recording does not exist.
    """
    if position_seconds < 0 or duration_seconds <= 0:
        return False
    if not Recording.objects.filter(id=recording_id).exists():
        return False
    if is_finished(position_seconds, duration_seconds):
        RecordingPosition.objects.filter(user=user, recording_id=recording_id).delete()
        return True
    if position_seconds < MIN_SECONDS:
        RecordingPosition.objects.filter(user=user, recording_id=recording_id).delete()
        return True
    RecordingPosition.objects.update_or_create(
        user=user,
        recording_id=recording_id,
        defaults={
            "position_seconds": position_seconds,
            "duration_seconds": duration_seconds,
        },
    )
    return True


def latest_unfinished(user: User) -> Position | None:
    """The recording the learner stopped partway through most recently."""
    row = RecordingPosition.objects.filter(user=user).order_by("-updated_at").first()
    if row is None:
        return None
    return Position(
        row.recording_id, row.position_seconds, row.duration_seconds, row.updated_at
    )


def positions_for(user: User, recording_ids: list[int]) -> dict[int, Position]:
    """Where the learner stopped in each of these recordings that they have a
    place in, for the player to resume there on any device."""
    rows = RecordingPosition.objects.filter(
        user=user, recording_id__in=recording_ids[:MAX_RECORDINGS_PER_REQUEST]
    )
    return {
        row.recording_id: Position(
            row.recording_id,
            row.position_seconds,
            row.duration_seconds,
            row.updated_at,
        )
        for row in rows
    }
