"""AI-dubbed shiurim (spec 79, J38m): a teacher's class in Spanish or Hebrew in
the teacher's own voice, only with the teacher's written consent, and only
heard once a person has reviewed the Torah terms.

`TeacherDubConsent` records the signed consent per language (revoking it
withdraws that teacher's dubs). `Dub` is one dubbed audio of one recording:
draft → reviewed → published (or withdrawn). Dubs are their own rows, not extra
`Recording`s, so they never appear as extra classes in listings, schedules,
feeds or progress.

Off until DUBBING_ENABLED (decisions D-22: languages and which teachers consent;
D-18: the AI provider and its budget).
"""

import uuid

from django.db import models

from tssite.media.models import Recording
from tssite.people.api import Teacher


class DubLanguage(models.TextChoices):
    # Spanish first (Sephardic communities in Latin America; to confirm, D-22)
    SPANISH = "es", "Español"
    HEBREW = "he", "עברית"


class TeacherDubConsent(models.Model):
    id = models.BigAutoField(primary_key=True)
    teacher = models.ForeignKey(
        Teacher, related_name="dub_consents", on_delete=models.CASCADE
    )
    language = models.CharField(max_length=8, choices=DubLanguage.choices)
    signed_on = models.DateField()
    # Where the signed form is kept (a file name or a note; never the form itself)
    note = models.CharField(max_length=255, blank=True, default="", db_default="")
    revoked_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["teacher", "language"]
        constraints = [
            models.UniqueConstraint(
                fields=["teacher", "language"], name="one_dub_consent_per_language"
            )
        ]

    def __str__(self) -> str:
        return f"{self.teacher} ({self.language})"


def dub_audio_location(instance: "Dub", filename: str) -> str:
    return f"dubs/{instance.language}/{instance.source_id}-{uuid.uuid4().hex[:12]}.mp3"


class Dub(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft (not heard by learners)"
        REVIEWED = "reviewed", "Reviewed"
        PUBLISHED = "published", "Published"
        WITHDRAWN = "withdrawn", "Withdrawn"

    id = models.BigAutoField(primary_key=True)
    source = models.ForeignKey(Recording, related_name="dubs", on_delete=models.CASCADE)
    language = models.CharField(max_length=8, choices=DubLanguage.choices)
    audio = models.FileField(upload_to=dub_audio_location, max_length=500, blank=True)
    provider = models.CharField(max_length=32)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.DRAFT, db_default="draft"
    )
    reviewed_by = models.CharField(
        max_length=120, blank=True, default="", db_default=""
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # The provider's translated transcript, for the reviewer
    transcript = models.TextField(blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["source", "language"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "language"], name="one_dub_per_language"
            )
        ]

    def __str__(self) -> str:
        return f"{self.source_id} ({self.language}, {self.status})"
