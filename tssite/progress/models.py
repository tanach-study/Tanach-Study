"""What each signed-in learner has done: what they learned and on which days.

Every row belongs to one user and is deleted with them. None of it is ever
shown on a public (cached) page: it is read and written only under /accounts/.
"""

from django.conf import settings
from django.db import models

from tssite.library.api import Unit
from tssite.media.api import Recording
from tssite.schedules.api import Schedule


class UnitCompletion(models.Model):
    """One "mark learned" of a unit (a perek). Append-only: the number of rows
    for a user and unit is how many times they learned it."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="unit_completions",
        on_delete=models.CASCADE,
    )
    unit = models.ForeignKey(Unit, related_name="completions", on_delete=models.CASCADE)
    # The recording the learner was on when they marked it, if any
    recording = models.ForeignKey(
        Recording,
        related_name="completions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    completed_at = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["user", "unit"])]
        ordering = ["completed_at", "id"]

    def __str__(self) -> str:
        return f"{self.user_id} learned unit {self.unit_id} at {self.completed_at}"


class RecordingPosition(models.Model):
    """The second a learner reached in a recording (one row per learner and
    recording), for the Today page's "continue" card."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    recording = models.ForeignKey(Recording, on_delete=models.CASCADE)
    position_seconds = models.PositiveIntegerField()
    duration_seconds = models.PositiveIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "recording"], name="one_position_per_recording"
            )
        ]
        indexes = [models.Index(fields=["user", "-updated_at"])]

    def __str__(self) -> str:
        return (
            f"{self.user_id}: recording {self.recording_id} at {self.position_seconds}s"
        )


class LearningDay(models.Model):
    """A day (in the learner's own time zone) on which they learned.

    A day counts toward a streak once the learner has listened for a minute or
    marked something learned (streaks themselves are a later task).
    """

    COUNTS_AFTER_SECONDS = 60

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="learning_days",
        on_delete=models.CASCADE,
    )
    day = models.DateField()
    listened_seconds = models.PositiveIntegerField(default=0)
    units_learned = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "day"], name="one_row_per_day")
        ]
        ordering = ["day"]

    def __str__(self) -> str:
        return f"{self.user_id} on {self.day}"

    @property
    def counts(self) -> bool:
        return (
            self.units_learned > 0 or self.listened_seconds >= self.COUNTS_AFTER_SECONDS
        )


class ScheduleFollow(models.Model):
    """A learner following a schedule (one row per learner and schedule)."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="schedule_follows",
        on_delete=models.CASCADE,
    )
    schedule = models.ForeignKey(
        Schedule, related_name="follows", on_delete=models.CASCADE
    )
    followed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "schedule"], name="one_follow_per_schedule"
            )
        ]
        ordering = ["followed_at", "id"]

    def __str__(self) -> str:
        return f"{self.user_id} follows {self.schedule_id}"
