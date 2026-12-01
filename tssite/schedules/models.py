"""Schedules: a start date, the days it pauses, and the classes it walks through."""

import datetime
import uuid

from django.db import models

from tssite.catalog.api import Class, schedule_classes
from tssite.schedules.holidays import is_holiday_skip


class Schedule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    name = models.CharField(max_length=256)
    start_date = models.DateField()

    class Meta:
        ordering = ["start_date", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"

    @staticmethod
    def class_queryset() -> models.QuerySet[Class]:
        """Every class a schedule walks through, in order."""
        return schedule_classes()

    def get_classes(
        self, until: datetime.date | None = None
    ) -> list[tuple[datetime.date, Class]]:
        """The [date, class] pairs from the start date through `until`.

        `until` defaults to today; pass a later date to see what is coming.
        """
        start_date = self.start_date
        today = until or datetime.date.today()
        diff = today - start_date
        if diff.days < 0:
            return []

        classes = self.class_queryset()
        # only get the number of classes between the start date and today
        # (at most one per day, the start date included)
        classes = classes[: diff.days + 1]

        date_iterator = 0
        class_iterator = 0
        curr_date = start_date + datetime.timedelta(days=date_iterator)

        schedule_pauses = self.schedulepause_set.all()

        to_return: list[tuple[datetime.date, Class]] = []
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
    schedule = models.ForeignKey(Schedule, on_delete=models.SET_DEFAULT, default=None)

    class Meta:
        ordering = ["start_date", "end_date"]

    def __str__(self) -> str:
        return f"{self.schedule.name}: {self.start_date} to {self.end_date}"
