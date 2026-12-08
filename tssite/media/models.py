"""Recordings: audio (and video) of a class on one part of the library."""

from django.conf import settings
from django.db import models

from tssite.core.audio_paths import (
    AudioKey,
    class_audio_path,
    talmud_audio_path,
    teamim_audio_path,
)
from tssite.library.api import Part, Series, Unit
from tssite.people.api import Teacher
from tssite.validators import validate_file_extension


def _audio_key(recording: "Recording") -> AudioKey:
    part = recording.part
    unit = part.unit
    book = unit.book
    group = book.group
    teacher = recording.teacher
    if teacher is None:
        raise ValueError("the recording has no teacher")
    series = recording.series
    return AudioKey(
        division=group.corpus_id,
        segment=group.slug,
        section=book.slug,
        section_title=book.title,
        unit=unit.slug,
        part=part.slug,
        series=series.slug or None,
        teacher_string=teacher.teacher_string,
    )


def recording_audio_location(instance: "Recording", filename: str) -> str:
    key = _audio_key(instance)
    if key.division == "talmud":
        return talmud_audio_path(
            key.segment or "", key.section, int(key.unit), key.teacher_string
        )
    return class_audio_path(key)


def teamim_reading_audio_location(instance: "TeamimReading", filename: str) -> str:
    reader = instance.reader
    if reader is None:
        raise ValueError("the reading has no reader")
    return teamim_audio_path(_audio_key(instance.recording), reader.teacher_string)


class MediaStatus(models.TextChoices):
    """What the last link check found for a recording's audio.

    "Nothing recorded" is not a status: it is a recording with no audio address
    (see `tssite.media.status.audio_state`), so it can never go stale.
    """

    UNCHECKED = "unchecked", "Not checked yet"
    OK = "ok", "Loads"
    BROKEN = "broken", "Missing from the CDN (404)"


class Recording(models.Model):
    id = models.BigAutoField(primary_key=True)
    part = models.ForeignKey(Part, related_name="recordings", on_delete=models.PROTECT)
    # Every recording has a series; the series with slug "" means "none".
    series = models.ForeignKey(
        Series, related_name="recordings", on_delete=models.PROTECT
    )
    teacher = models.ForeignKey(
        Teacher,
        related_name="recordings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    audio = models.FileField(
        upload_to=recording_audio_location,
        validators=[validate_file_extension],
        default=None,
        null=True,
        blank=True,
        max_length=500,
    )
    audio_url = models.CharField(max_length=1024, null=True, blank=True)
    video_url = models.CharField(max_length=1024, null=True, blank=True)
    date = models.DateTimeField(null=True, blank=True)
    # Written by `manage.py check_media` (and `seed_known_broken`); nothing else
    # sets them. `db_default` keeps INSERTs from the previous release's code valid.
    media_status = models.CharField(
        max_length=16,
        choices=MediaStatus,
        default=MediaStatus.UNCHECKED,
        db_default=MediaStatus.UNCHECKED,
    )
    media_checked_at = models.DateTimeField(null=True, blank=True)
    # The audio file's size in bytes (Content-Length of the last check): the
    # podcast feeds' <enclosure length>.
    audio_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    # Release 4 (spec 26): what the class is about, for the library and search
    description = models.TextField(blank=True, default="", db_default="")
    # A list of short strings ("Gideon", "idolatry")
    topics = models.JSONField(default=list, blank=True, db_default=[])
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["part", "series", "-date", "id"]

    def __str__(self) -> str:
        return f"{self.part} by {self.teacher}"


class TeamimReading(models.Model):
    """A reader's reading of the text with the cantillation marks (teamim)."""

    id = models.BigAutoField(primary_key=True)
    recording = models.ForeignKey(
        Recording, related_name="teamim_readings", on_delete=models.CASCADE
    )
    reader = models.ForeignKey(
        Teacher,
        related_name="teamim_readings",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    audio = models.FileField(
        upload_to=teamim_reading_audio_location,
        default=None,
        null=True,
        blank=True,
        max_length=500,
    )
    media_status = models.CharField(
        max_length=16,
        choices=MediaStatus,
        default=MediaStatus.UNCHECKED,
        db_default=MediaStatus.UNCHECKED,
    )
    media_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.recording} read by {self.reader}"


class Video(models.Model):
    """One of Tanach Study's own YouTube videos. Written by the YouTube sync
    (spec 20); the site only embeds videos that are `embeddable` and linked."""

    id = models.BigAutoField(primary_key=True)
    youtube_id = models.CharField(max_length=32, unique=True)
    # Hebrew titles are stored exactly as YouTube gives them
    title = models.CharField(max_length=512, blank=True, default="", db_default="")
    description = models.TextField(blank=True, default="", db_default="")
    published_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    # A list of YouTube playlist ids (strings)
    playlist_ids = models.JSONField(default=list, blank=True, db_default=[])
    channel = models.CharField(max_length=128, blank=True, default="", db_default="")
    embeddable = models.BooleanField(default=True, db_default=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-published_at", "id"]

    def __str__(self) -> str:
        return self.title or self.youtube_id


class VideoLink(models.Model):
    """A video tied to a perek, a part, or a teacher. Only `confirmed` links are
    shown on the site; `suggested` ones wait in the admin for a person."""

    class Kind(models.TextChoices):
        PEREK = "perek", "Perek"
        PARASHA = "parasha", "Parasha"
        MISHNA = "mishna", "Mishna"
        DAF = "daf", "Daf"
        EVENT = "event", "Event"
        TEACHER = "teacher", "Teacher"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        SUGGESTED = "suggested", "Suggested"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"

    class SuggestedBy(models.TextChoices):
        AI = "ai", "AI"
        TITLE_RULE = "title-rule", "Title rule"
        STAFF = "staff", "Staff"

    id = models.BigAutoField(primary_key=True)
    video = models.ForeignKey(Video, related_name="links", on_delete=models.CASCADE)
    unit = models.ForeignKey(
        Unit,
        related_name="video_links",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    part = models.ForeignKey(
        Part,
        related_name="video_links",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    teacher = models.ForeignKey(
        Teacher,
        related_name="video_links",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    kind = models.CharField(
        max_length=16, choices=Kind.choices, default=Kind.PEREK, db_default=Kind.PEREK
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.SUGGESTED,
        db_default=Status.SUGGESTED,
    )
    confidence = models.FloatField(null=True, blank=True)
    suggested_by = models.CharField(
        max_length=16,
        choices=SuggestedBy.choices,
        default=SuggestedBy.STAFF,
        db_default=SuggestedBy.STAFF,
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["unit", "status"], name="videolink_unit_status")
        ]

    def __str__(self) -> str:
        return f"{self.video_id} -> {self.kind} ({self.status})"


class DailyStat(models.Model):
    """Anonymous counts for one recording on one day (spec 60; decision D-36).

    Aggregates only: no user, no IP, no cookie, nothing that says who listened.
    `day` is the America/New_York date. Rows are only written while
    STATS_BEACON_ENABLED is on.
    """

    id = models.BigAutoField(primary_key=True)
    day = models.DateField()
    recording = models.ForeignKey(
        Recording, related_name="daily_stats", on_delete=models.CASCADE
    )
    plays = models.PositiveIntegerField(default=0, db_default=0)
    completions = models.PositiveIntegerField(default=0, db_default=0)
    minutes = models.PositiveIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["-day", "recording"]
        constraints = [
            models.UniqueConstraint(
                fields=["day", "recording"], name="one_stat_per_day_recording"
            )
        ]

    def __str__(self) -> str:
        return f"{self.day} {self.recording_id}: {self.plays} plays"
