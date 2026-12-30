"""What each signed-in learner has done: what they learned and on which days.

Every row belongs to one user and is deleted with them. None of it is ever
shown on a public (cached) page: it is read and written only under /accounts/.
"""

from django.conf import settings
from django.db import models

from tssite.library.api import Book, Unit
from tssite.media.api import Recording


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


class OwnPaceTrack(models.Model):
    """A sefer, a masechet of Mishna or a run of dapim that a learner learns at
    their own pace: no dates, just the next class.

    How far they are is read from their `UnitCompletion` rows made since the
    track started, so "Mark learned" on a perek page moves the track along too.
    `first_unit` and `last_unit` narrow the book to a run of units (dapim);
    both empty means the whole book.
    """

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="own_pace_tracks",
        on_delete=models.CASCADE,
    )
    book = models.ForeignKey(Book, related_name="+", on_delete=models.CASCADE)
    first_unit = models.ForeignKey(
        Unit, related_name="+", on_delete=models.CASCADE, null=True, blank=True
    )
    last_unit = models.ForeignKey(
        Unit, related_name="+", on_delete=models.CASCADE, null=True, blank=True
    )
    started_at = models.DateTimeField()
    # Set when every class in the track has been learned
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "started_at"])]
        ordering = ["-started_at", "-id"]

    def __str__(self) -> str:
        return f"{self.user_id} learns book {self.book_id} at their own pace"
