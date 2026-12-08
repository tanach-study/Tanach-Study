"""Saving and reading what a learner has done.

Plain functions over the models, with no HTTP in them; the views in
web/views/progress.py call these. Every function takes the learner and only
ever touches that learner's rows.
"""

import datetime
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, F, Max

from tssite.media.api import Recording, TeamimReading
from tssite.progress.models import (
    ContinuousPlayback,
    LearnerSettings,
    LearningDay,
    RecordingPosition,
    UnitCompletion,
)
from tssite.progress.prefs import TextPrefs, read_prefs
from tssite.progress.review import review_enabled, schedule_review

# A save may add at most this much listening (the page saves every 15 seconds,
# so more than this is a stale tab or a bad client, not listening).
MAX_LISTENED_PER_SAVE = 120
# Offer to resume only between these margins: near the start there is nothing
# to resume, near the end the recording is as good as finished.
RESUME_AFTER_SECONDS = 10
RESUME_BEFORE_END_SECONDS = 10
# The most recordings one request may ask about (a perek page has a handful).
MAX_RECORDINGS_PER_REQUEST = 50


@dataclass(frozen=True)
class Position:
    recording_id: int
    position: int
    duration: int
    updated_at: datetime.datetime

    @property
    def resumable(self) -> bool:
        return self.position >= RESUME_AFTER_SECONDS and (
            self.duration == 0
            or self.position <= self.duration - RESUME_BEFORE_END_SECONDS
        )


@dataclass(frozen=True)
class Learned:
    """How many times the learner marked a recording's perek (unit) learned."""

    times: int
    last: datetime.datetime | None


def _record_day(
    user: User, day: datetime.date, listened: int = 0, learned: int = 0
) -> None:
    """Add to the learner's row for `day`, creating it if needed."""
    row, created = LearningDay.objects.get_or_create(
        user=user,
        day=day,
        defaults={"listened_seconds": listened, "units_learned": learned},
    )
    if not created and (listened or learned):
        LearningDay.objects.filter(pk=row.pk).update(
            listened_seconds=F("listened_seconds") + listened,
            units_learned=F("units_learned") + learned,
        )


def save_position(
    user: User,
    recording_id: int,
    position: int,
    duration: int,
    listened: int,
    day: datetime.date,
) -> Position | None:
    """Remember where the learner is in a recording. None if there is no such
    recording."""
    if not Recording.objects.filter(pk=recording_id).exists():
        return None
    duration = max(0, duration)
    position = max(0, position)
    if duration:
        position = min(position, duration)
    listened = min(max(0, listened), MAX_LISTENED_PER_SAVE)
    with transaction.atomic():
        row, _ = RecordingPosition.objects.get_or_create(
            user=user, recording_id=recording_id
        )
        row.position_seconds = position
        if duration:
            row.duration_seconds = duration
        row.furthest_seconds = max(row.furthest_seconds, position)
        row.save()
        if listened:
            _record_day(user, day, listened=listened)
    return _position(row)


def _position(row: RecordingPosition) -> Position:
    return Position(
        recording_id=row.recording_id,
        position=row.position_seconds,
        duration=row.duration_seconds,
        updated_at=row.updated_at,
    )


def positions_for(user: User, recording_ids: list[int]) -> dict[int, Position]:
    rows = RecordingPosition.objects.filter(
        user=user, recording_id__in=recording_ids[:MAX_RECORDINGS_PER_REQUEST]
    )
    return {row.recording_id: _position(row) for row in rows}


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
        if review_enabled():
            # Spec 62: due again a week and a month from this local day
            schedule_review(user, unit_id, day)
    return learned_for(user, [recording_id])[recording_id]


def undo_learned(user: User, recording_id: int) -> Learned | None:
    """Take back the learner's latest "learned" of this recording's perek."""
    unit_id = _unit_of([recording_id]).get(recording_id)
    if unit_id is None:
        return None
    latest = (
        UnitCompletion.objects.filter(user=user, unit_id=unit_id)
        .order_by("-completed_at", "-id")
        .first()
    )
    if latest is not None:
        latest.delete()
    return learned_for(user, [recording_id])[recording_id]


def latest_unfinished(user: User) -> RecordingPosition | None:
    """The recording the learner most recently stopped partway through."""
    for row in RecordingPosition.objects.filter(user=user).order_by("-updated_at")[:20]:
        if _position(row).resumable:
            return row
    return None


def learned_unit_ids_between(
    user: User,
    unit_ids: list[int],
    start: datetime.datetime,
    end: datetime.datetime,
) -> set[int]:
    """Which of these units the learner marked learned from `start` up to `end`
    (a local day's bounds)."""
    return set(
        UnitCompletion.objects.filter(
            user=user, unit__in=unit_ids, completed_at__gte=start, completed_at__lt=end
        ).values_list("unit", flat=True)
    )


def learned_unit_ids(user: User, unit_ids: list[int]) -> set[int]:
    """Which of these units (perakim) the learner has ever marked learned."""
    return set(
        UnitCompletion.objects.filter(user=user, unit__in=unit_ids).values_list(
            "unit", flat=True
        )
    )


@dataclass(frozen=True)
class ContinuousState:
    """Where a learner stopped in the continuous טעמים reading."""

    reading_id: int | None
    position: float
    scope: str


def continuous_state(user: User) -> ContinuousState | None:
    """The learner's place in the continuous reading, or None if they have none."""
    row = ContinuousPlayback.objects.filter(user=user).first()
    if row is None:
        return None
    return ContinuousState(row.reading_id, row.position_seconds, row.scope)


def save_continuous(
    user: User, reading_id: int | None, position: float, scope: str
) -> ContinuousState | None:
    """Remember the place; None if the reading does not exist."""
    if (
        reading_id is not None
        and not TeamimReading.objects.filter(pk=reading_id).exists()
    ):
        return None
    ContinuousPlayback.objects.update_or_create(
        user=user,
        defaults={
            "reading_id": reading_id,
            "position_seconds": position,
            "scope": scope,
        },
    )
    return ContinuousState(reading_id, position, scope)


def saved_text_prefs(user: User) -> TextPrefs | None:
    """How the learner likes the text of a perek, or None if they have not saved any."""
    row = LearnerSettings.objects.filter(user=user).first()
    if row is None or not row.text_prefs:
        return None
    return read_prefs(row.text_prefs)


def save_text_prefs(user: User, prefs: TextPrefs) -> TextPrefs:
    row, _ = LearnerSettings.objects.get_or_create(user=user)
    row.text_prefs = prefs.model_dump()
    row.save(update_fields=["text_prefs"])
    return prefs


INTERFACE_LANGUAGES = ("en", "he")


def interface_language(user: User) -> str:
    """The language the learner chose for their own pages ("en" until they choose)."""
    row = LearnerSettings.objects.filter(user=user).only("ui_language").first()
    if row is None or row.ui_language not in INTERFACE_LANGUAGES:
        return "en"
    return str(row.ui_language)


def save_interface_language(user: User, language: str) -> str:
    if language not in INTERFACE_LANGUAGES:
        raise ValueError(f"unknown interface language {language!r}")
    row, _ = LearnerSettings.objects.get_or_create(user=user)
    row.ui_language = language
    row.save(update_fields=["ui_language"])
    return language
