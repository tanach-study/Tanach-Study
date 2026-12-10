"""Schedules: a start date, the days it pauses, and the classes it walks through."""

import datetime
import uuid

from django.conf import settings
from django.db import models
from django.utils.timezone import now

from tssite.catalog.api import Lesson, schedule_lessons
from tssite.schedules.plan import learning_dates


class ScheduleQuerySet(models.QuerySet["Schedule"]):
    def public(self) -> "ScheduleQuerySet":
        """The schedules on the public pages and feeds: not a learner's own."""
        return self.filter(owner__isnull=True)

    def personal(self) -> "ScheduleQuerySet":
        return self.filter(owner__isnull=False)


class Calendar(models.TextChoices):
    """Which holiday calendar a schedule (or a learner) keeps: outside Israel
    the second day of yom tov is a holiday too."""

    DIASPORA = "diaspora", "Outside Israel"
    ISRAEL = "israel", "Israel"


class MediaPref(models.TextChoices):
    """What a learner would rather do with a lesson: hear it or watch it."""

    LISTEN = "listen", "Listen"
    WATCH = "watch", "Watch"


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
    # Release 2. Public schedules keep the diaspora calendar (what they always did)
    calendar = models.CharField(
        max_length=16,
        choices=Calendar.choices,
        default=Calendar.DIASPORA,
        db_default=Calendar.DIASPORA,
    )
    # An official schedule anyone can follow (the WhatsApp group's שניים ליום,
    # the daily parasha, Mishna in a year, Daf Yomi)
    is_featured = models.BooleanField(default=False, db_default=False)
    # A readable address (/schedules/<slug>/); unique when not empty
    slug = models.SlugField(max_length=64, blank=True, default="", db_default="")

    # Release 3. Listen or watch first on the Today page and in messages
    media_pref = models.CharField(
        max_length=8,
        choices=MediaPref.choices,
        default=MediaPref.LISTEN,
        db_default=MediaPref.LISTEN,
    )
    # The secret in this schedule's private calendar (ICS) and podcast feeds;
    # empty until the owner turns the feed on, and replaced to revoke it
    feed_token = models.UUIDField(null=True, blank=True, unique=True, default=None)

    objects = ScheduleQuerySet.as_manager()

    class Meta:
        ordering = ["start_date", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["slug"],
                condition=~models.Q(slug=""),
                name="unique_schedule_slug",
            )
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.id})"

    def get_classes(
        self, until: datetime.date | None = None
    ) -> list[tuple[datetime.date, Lesson]]:
        """The [date, class] pairs from the start date through `until`.

        `until` defaults to today; pass a later date to see what is coming.
        """
        today = until or datetime.date.today()
        if today < self.start_date:
            return []
        # only get the number of classes between the start date and today
        # (at most one per day, the start date included)
        classes = schedule_lessons((today - self.start_date).days + 1)
        dates = learning_dates(self.start_date, self.schedulepause_set.all(), today)
        return list(zip(dates, classes, strict=False))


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


class ScheduleFollow(models.Model):
    """A learner following a featured (shared) schedule."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="schedule_follows",
        on_delete=models.CASCADE,
    )
    schedule = models.ForeignKey(
        Schedule, related_name="follows", on_delete=models.CASCADE
    )
    created_at = models.DateTimeField(default=now)
    active = models.BooleanField(default=True, db_default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "schedule"], name="one_follow_per_user_schedule"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user_id} follows {self.schedule_id}"
