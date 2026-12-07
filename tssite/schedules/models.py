"""Schedules: a start date, the days it pauses, and the classes it walks through."""

import datetime
import uuid

from django.conf import settings
from django.db import models
from django.utils.timezone import now

from tssite.catalog.api import Lesson, schedule_lessons
from tssite.schedules.holidays import is_holiday_skip


class Schedule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    name = models.CharField(max_length=256)
    start_date = models.DateField()
    # A learner's own schedule. Public schedules (and every schedule made before
    # accounts) have no owner.
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="owned_schedules",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    # What it walks through (see tssite/schedules/tracks.py). The database
    # defaults let the previous release, which does not know these columns,
    # keep inserting schedules while a deploy runs.
    track = models.CharField(max_length=64, default="nach", db_default="nach")
    per_day = models.PositiveSmallIntegerField(default=1, db_default=1)
    # The owner's IANA time zone: "today" for this schedule is today there
    timezone = models.CharField(max_length=64, default="UTC", db_default="UTC")
    # A learner has one active schedule; starting another archives the last
    active = models.BooleanField(default=True, db_default=True)
    created_at = models.DateTimeField(default=now, null=True, blank=True)

    class Meta:
        ordering = ["start_date", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"

    def get_classes(
        self, until: datetime.date | None = None
    ) -> list[tuple[datetime.date, Lesson]]:
        """The [date, class] pairs from the start date through `until`.

        `until` defaults to today; pass a later date to see what is coming.
        """
        start_date = self.start_date
        today = until or datetime.date.today()
        diff = today - start_date
        if diff.days < 0:
            return []

        # only get the number of classes between the start date and today
        # (at most one per day, the start date included)
        classes = schedule_lessons(diff.days + 1)

        date_iterator = 0
        class_iterator = 0
        curr_date = start_date + datetime.timedelta(days=date_iterator)

        schedule_pauses = self.schedulepause_set.all()

        to_return: list[tuple[datetime.date, Lesson]] = []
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

            # always skip saturdays and yom tov
            skip_date = False
            if curr_date.weekday() == 5:  # Monday = 0; Sunday = 6
                skip_date = True
            if is_holiday_skip(curr_date):
                skip_date = True

            if skip_date:
                date_iterator += 1
                curr_date = start_date + datetime.timedelta(days=date_iterator)
                continue

            # output the class with the date
            to_return.append((curr_date, classes[class_iterator]))

            date_iterator += 1
            class_iterator += 1
            curr_date = start_date + datetime.timedelta(days=date_iterator)

        return to_return


class SchedulePause(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    start_date = models.DateField()
    end_date = models.DateField()
    # CASCADE: with the old SET_DEFAULT (default None) on a required column,
    # deleting a schedule that had pauses failed with an IntegrityError.
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE)

    class Meta:
        ordering = ["start_date", "end_date"]

    def __str__(self) -> str:
        return f"{self.schedule.name}: {self.start_date} to {self.end_date}"
