"""Summaries of perakim and the daily posts.

Both are written by staff in the admin and shown on public pages only once
published. Neither belongs to a learner: deleting the user who wrote one keeps
it (`created_by` becomes null).
"""

from django.conf import settings
from django.db import models

from tssite.library.api import Unit


class Language(models.TextChoices):
    ENGLISH = "en", "English"
    HEBREW = "he", "Hebrew"


class Status(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class PerekSummary(models.Model):
    """The summary of one perek (a unit) in one language, from one source."""

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="summaries", on_delete=models.CASCADE)
    language = models.CharField(
        max_length=2, choices=Language.choices, default=Language.ENGLISH
    )
    body = models.TextField()
    # Where it comes from: "Tanach Study", "שניים ליום, Yeshivat Har Etzion"...
    source_name = models.CharField(max_length=128, default="Tanach Study")
    source_url = models.URLField(blank=True, default="")
    credit = models.CharField(max_length=256, blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name_plural = "perek summaries"
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "language", "source_name"],
                name="one_summary_per_unit_language_source",
            )
        ]

    def __str__(self) -> str:
        return f"{self.unit} ({self.language}, {self.source_name})"


class DailyPost(models.Model):
    """What staff write once for a schedule's day; the site, the email and the
    WhatsApp message all read it. `day` is a date in the schedule's time zone."""

    id = models.BigAutoField(primary_key=True)
    day = models.DateField()
    # A string reference: content sits below schedules, so it does not import it
    schedule = models.ForeignKey(
        "tssite.Schedule", related_name="daily_posts", on_delete=models.CASCADE
    )
    title = models.CharField(max_length=256, blank=True, default="")
    body_en = models.TextField(blank=True, default="")
    body_he = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-day"]
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "day"], name="one_post_per_schedule_day"
            )
        ]

    def __str__(self) -> str:
        return f"{self.day}: {self.title or self.schedule_id}"
