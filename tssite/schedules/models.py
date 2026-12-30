"""Schedules: a start date, the days it pauses, and the classes it walks through.

A schedule with no owner is a public one and walks through every class in order
(`catalog.schedule_lessons`). A schedule with an owner belongs to one learner and
walks through the recordings they put in it, in their order (`ScheduleItem`).
"""

import datetime
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from tssite.catalog.api import Lesson, lessons, schedule_lessons, with_nodes
from tssite.media.api import Recording
from tssite.schedules.holidays import (
    DAY_TYPE_KEYS,
    DEFAULT_SKIP,
    SkipRules,
    schedule_today,
)


class Schedule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    name = models.CharField(max_length=256)
    start_date = models.DateField()
    # Days' worth of classes per learning day: 1 is one class a day, 2 is "Daily
    # Tanach" (the WhatsApp group's pace)
    pace = models.PositiveSmallIntegerField(
        default=1,
        db_default=1,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
    )

    # Which days hold no class. The defaults are how every schedule has run: the
    # diaspora's calendar, and every kind of day skipped.
    calendar = models.CharField(
        max_length=8,
        choices=[("diaspora", "Diaspora"), ("israel", "Israel")],
        default="diaspora",
        db_default="diaspora",
        help_text="Israel keeps one day of yom tov where the diaspora keeps two.",
    )
    # The types of day that hold no class (see holidays.DAY_TYPES), as a comma-separated
    # list so the database default is a plain string. The default is every schedule's
    # behaviour so far: Shabbat, yom tov, Purim and Tisha B'Av.
    skip_days = models.CharField(
        max_length=300,
        blank=True,
        default=",".join(DEFAULT_SKIP),
        db_default=",".join(DEFAULT_SKIP),
        help_text="Types of day with no class, separated by commas.",
    )

    # The learner who built this schedule from their own list of recordings; empty
    # for the public schedules, which walk through every class.
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="schedules",
    )

    class Meta:
        ordering = ["start_date", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"

    @property
    def skip_rules(self) -> SkipRules:
        return SkipRules(
            calendar="israel" if self.calendar == "israel" else "diaspora",
            skip=frozenset(self.skip_day_types),
        )

    @property
    def skip_day_types(self) -> list[str]:
        """The types of day this schedule skips, as a list."""
        return [kind for kind in self.skip_days.split(",") if kind]

    def clean(self) -> None:
        unknown = [kind for kind in self.skip_day_types if kind not in DAY_TYPE_KEYS]
        if unknown:
            raise ValidationError(f"Unknown types of day: {', '.join(unknown)}.")

    def own_lessons(self) -> list[Lesson]:
        """The recordings the owner put in this schedule, in their order."""
        ids = list(
            ScheduleItem.objects.filter(schedule=self).values_list(
                "recording_id", flat=True
            )
        )
        found = lessons(with_nodes(Recording.objects.filter(id__in=ids)))
        by_id = {lesson.id: lesson for lesson in found}
        return [by_id[i] for i in ids if i in by_id]

    def _lessons(self, limit: int) -> list[Lesson]:
        """The first `limit` classes this schedule walks through."""
        if self.owner_id is None:
            return schedule_lessons(limit)
        return self.own_lessons()[:limit]

    def get_classes(
        self, until: datetime.date | None = None
    ) -> list[tuple[datetime.date, list[Lesson]]]:
        """The [date, classes] pairs from the start date through `until`: `pace`
        classes a day (fewer on the last day of the schedule).

        `until` defaults to today; pass a later date to see what is coming.
        """
        start_date = self.start_date
        today = until or schedule_today()
        diff = today - start_date
        if diff.days < 0:
            return []

        # only get the classes between the start date and today
        # (at most `pace` per day, the start date included)
        classes = self._lessons((diff.days + 1) * self.pace)

        date_iterator = 0
        class_iterator = 0
        curr_date = start_date + datetime.timedelta(days=date_iterator)

        schedule_pauses = self.schedulepause_set.all()
        rules = self.skip_rules

        to_return: list[tuple[datetime.date, list[Lesson]]] = []
        while curr_date <= today and class_iterator < len(classes):
            # get the next date to display

            # skip any date in a SchedulePause
            for pause in schedule_pauses:
                if pause.start_date == curr_date:
                    pause_dur = pause.end_date - pause.start_date
                    skipped_days = pause_dur.days
                    if skipped_days == 0:
                        skipped_days = 1
                    date_iterator += skipped_days
                    curr_date = start_date + datetime.timedelta(days=date_iterator)

            # skip the days this schedule's rules skip
            if rules.skips(curr_date):
                date_iterator += 1
                curr_date = start_date + datetime.timedelta(days=date_iterator)
                continue

            # output the class with the date
            to_return.append(
                (curr_date, classes[class_iterator : class_iterator + self.pace])
            )

            date_iterator += 1
            class_iterator += self.pace
            curr_date = start_date + datetime.timedelta(days=date_iterator)

        return to_return


class SchedulePause(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    start_date = models.DateField()
    end_date = models.DateField()
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE)

    class Meta:
        ordering = ["start_date", "end_date"]

    def days(self) -> tuple[datetime.date, datetime.date]:
        """The first and last day this pause skips: `end_date` is the day classes
        resume for a pause of several days, and a pause with `end_date` equal to
        `start_date` skips that one day."""
        days = max(1, (self.end_date - self.start_date).days)
        return self.start_date, self.start_date + datetime.timedelta(days=days - 1)

    def clean(self) -> None:
        # a form can leave a date empty; the field's own error covers it
        dates: list[datetime.date | None] = [self.start_date, self.end_date]
        if None in dates:
            return
        if self.end_date < self.start_date:
            raise ValidationError("A pause cannot end before it starts.")
        schedule = self.schedule
        if self.start_date < schedule.start_date:
            raise ValidationError(
                f"A pause cannot start before the schedule does ({schedule.start_date:%b} {schedule.start_date.day})."
            )
        first, last = self.days()
        for other in SchedulePause.objects.filter(schedule_id=self.schedule_id).exclude(
            pk=self.pk
        ):
            other_first, other_last = other.days()
            if first <= other_last and other_first <= last:
                raise ValidationError(
                    f"This pause overlaps the one from {other.start_date:%b} {other.start_date.day} to {other.end_date:%b} {other.end_date.day}."
                )

    def __str__(self) -> str:
        return f"{self.schedule.name}: {self.start_date} to {self.end_date}"


class ScheduleItem(models.Model):
    """One recording in a learner's own schedule, at its place in their order."""

    id = models.BigAutoField(primary_key=True)
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE)
    recording = models.ForeignKey(Recording, on_delete=models.CASCADE, related_name="+")
    # 0 is the first class; the owner reorders by swapping neighbours
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return (
            f"{self.schedule.name}: {self.position + 1}. recording {self.recording_id}"
        )
