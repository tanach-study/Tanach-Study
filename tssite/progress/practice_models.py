"""Release 12 (spec 73): reading practice and the challenge.

`ReadingAttempt` is a learner reading a pasuk (or a part) aloud, scored against
the טעמים recording (spec 74). The recording itself is personal data: it lives in
a *private* bucket (O-14) under `audio_key`, is deleted after 30 days
(`prune_practice_audio`), and is queued for deletion (`PendingAudioDeletion`) when
the account is deleted. `ChallengeLevel` and `Badge` are the fun part.

Off until READING_PRACTICE_ENABLED (decision D-20).
"""

from django.conf import settings
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from tssite.library.api import Book


class ReadingAttempt(models.Model):
    class Provider(models.TextChoices):
        # Our own scorer (alignment + pitch, spec 74) or RoboRebbe (D-20)
        OWN = "own", "Our scorer"
        ROBOREBBE = "roborebbe", "RoboRebbe"
        FAKE = "fake", "Test scorer"

    class Reference(models.TextChoices):
        # Sephardic first
        SEPHARDI = "sephardi", "Sephardic"
        ASHKENAZI = "ashkenazi", "Ashkenazic"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reading_attempts",
        on_delete=models.CASCADE,
    )
    book = models.ForeignKey(Book, related_name="+", on_delete=models.CASCADE)
    chapter = models.PositiveSmallIntegerField()
    verse_start = models.PositiveSmallIntegerField()
    verse_end = models.PositiveSmallIntegerField()
    # In the private practice bucket; "" once the audio is deleted
    audio_key = models.CharField(max_length=255, blank=True, default="", db_default="")
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    # {"good": [...], "work_on": [{"word": ..., "tip": ...}], ...}
    feedback = models.JSONField(default=dict, blank=True, db_default={})
    provider = models.CharField(
        max_length=16, choices=Provider.choices, default=Provider.OWN, db_default="own"
    )
    reference = models.CharField(
        max_length=16,
        choices=Reference.choices,
        default=Reference.SEPHARDI,
        db_default="sephardi",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.user_id} read {self.book_id} {self.chapter}:{self.verse_start}"


class ChallengeLevel(models.Model):
    """A level of "Take the challenge" (Torah, Haftara and Tehillim first)."""

    id = models.BigAutoField(primary_key=True)
    slug = models.SlugField(max_length=64, unique=True)
    title = models.CharField(max_length=120)
    title_he = models.CharField(max_length=120, blank=True, default="", db_default="")
    sequence = models.PositiveSmallIntegerField(default=0, db_default=0)
    # e.g. {"attempts": 3, "min_score": 70, "section": "torah"}
    requirements = models.JSONField(default=dict, blank=True, db_default={})

    class Meta:
        ordering = ["sequence", "slug"]

    def __str__(self) -> str:
        return self.title


class Badge(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="badges", on_delete=models.CASCADE
    )
    slug = models.SlugField(max_length=64)
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["earned_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "slug"], name="one_badge_each")
        ]

    def __str__(self) -> str:
        return f"{self.user_id}: {self.slug}"


class PendingAudioDeletion(models.Model):
    """A learner recording to delete from the private bucket (no user: the
    account may be gone). `prune_practice_audio` empties this queue."""

    id = models.BigAutoField(primary_key=True)
    key = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.key


@receiver(pre_delete, sender=settings.AUTH_USER_MODEL)
def queue_practice_audio(
    sender: type[models.Model], instance: models.Model, **kwargs: object
) -> None:
    """Deleting an account queues its recordings for deletion from the bucket
    (the attempts themselves go with the account)."""
    keys = (
        ReadingAttempt.objects.filter(user_id=instance.pk)
        .exclude(audio_key="")
        .values_list("audio_key", flat=True)
    )
    PendingAudioDeletion.objects.bulk_create(
        [PendingAudioDeletion(key=key) for key in keys]
    )
