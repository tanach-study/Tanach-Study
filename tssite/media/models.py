"""Recordings: audio (and video) of a class on one part of the library."""

from django.db import models

from tssite.core.audio_paths import (
    AudioKey,
    class_audio_path,
    talmud_audio_path,
    teamim_audio_path,
)
from tssite.library.api import Part, Series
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
    # Which legacy row this was copied from ("class:12", "talmud:7"), so the copy
    # can be repeated until the legacy models are dropped. Null for new recordings.
    legacy_key = models.CharField(max_length=32, unique=True, null=True, blank=True)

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
    legacy_key = models.CharField(max_length=32, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.recording} read by {self.reader}"
