"""Release 7 tables (spec 46): transcripts and their lines, the word timings of
the טעמים readings, pasuk markers, chapters and the five-line note sheet.

Time is always whole milliseconds (`*_ms`, integers), never float seconds. Every
column a later spec adds sits here, in the one migration (0050), with a
`db_default` or null, so the previous release's code keeps inserting.

Nothing here is public by itself: a transcript, a chapter or a note shows on the
site only once a person has published it (C-3), and a word timing only once a
person has checked it.
"""

from collections.abc import Iterable

from django.conf import settings
from django.db import models
from django.db.models.base import ModelBase
from django.db.models.functions import Now

from tssite.library.api import Book
from tssite.media.api import Recording, TeamimReading
from tssite.transcripts.text import search_form


class Pipeline(models.TextChoices):
    SOFER = "sofer", "Sofer.ai"
    IVRIT = "ivrit", "ivrit.ai Whisper"
    WHISPER = "whisper", "Whisper (faster-whisper)"
    MANUAL = "manual", "Typed by a person"
    FAKE = "fake", "Fake (tests and dry runs)"


class TranscriptStatus(models.TextChoices):
    # A machine draft: never shown to the public (C-3)
    MACHINE = "machine", "Machine draft"
    IN_REVIEW = "in_review", "In review"
    PUBLISHED = "published", "Published"


class SegmentLanguage(models.TextChoices):
    EN = "en", "English"
    HE = "he", "Hebrew"
    MIXED = "mixed", "Mixed"


class Source(models.TextChoices):
    MANUAL = "manual", "Added by a person"
    AUTO = "auto", "Suggested by the machine"


class DraftStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class MarkerStatus(models.TextChoices):
    SUGGESTED = "suggested", "Suggested"
    CONFIRMED = "confirmed", "Confirmed"


class Transcript(models.Model):
    """What was said in one recording, line by line."""

    id = models.BigAutoField(primary_key=True)
    recording = models.OneToOneField(
        Recording, related_name="transcript", on_delete=models.CASCADE
    )
    pipeline = models.CharField(
        max_length=16,
        choices=Pipeline.choices,
        default=Pipeline.MANUAL,
        db_default=Pipeline.MANUAL,
    )
    model_version = models.CharField(
        max_length=200, blank=True, default="", db_default=""
    )
    status = models.CharField(
        max_length=16,
        choices=TranscriptStatus.choices,
        default=TranscriptStatus.MACHINE,
        db_default=TranscriptStatus.MACHINE,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # The languages heard, e.g. "en+he"
    language_mix = models.CharField(
        max_length=16, blank=True, default="", db_default=""
    )
    # Where an import came from ("pilot:shofetim-06"), so importing again
    # updates the draft instead of failing; null for a transcript made here
    source_key = models.CharField(max_length=200, unique=True, null=True, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())
    updated_at = models.DateTimeField(auto_now=True, db_default=Now())

    class Meta:
        ordering = ["recording_id"]
        indexes = [models.Index(fields=["status"], name="transcript_status")]

    def __str__(self) -> str:
        return f"Transcript of recording {self.recording_id} ({self.status})"


class TranscriptSegment(models.Model):
    """One line: 5 to 15 seconds of speech."""

    id = models.BigAutoField(primary_key=True)
    transcript = models.ForeignKey(
        Transcript, related_name="segments", on_delete=models.CASCADE
    )
    index = models.PositiveIntegerField()
    start_ms = models.PositiveIntegerField()
    end_ms = models.PositiveIntegerField()
    text = models.TextField()
    # The player sets `dir` from this: he is rtl, en is ltr, mixed is auto
    language = models.CharField(
        max_length=8,
        choices=SegmentLanguage.choices,
        default=SegmentLanguage.MIXED,
        db_default=SegmentLanguage.MIXED,
    )
    speaker = models.CharField(max_length=100, blank=True, default="", db_default="")
    # The text as search matches it: no vowels or טעמים, lower case, no
    # punctuation (`tssite.transcripts.text.search_form`). Kept in step on save.
    search_text = models.TextField(blank=True, default="", db_default="")
    # A pasuk quoted in this line, as "chapter:verse" or "1:1-2" (from the
    # import's pasuk snap); blank when none
    verse_ref = models.CharField(max_length=32, blank=True, default="", db_default="")

    class Meta:
        ordering = ["transcript_id", "index"]
        constraints = [
            models.UniqueConstraint(
                fields=["transcript", "index"], name="segment_unique_index"
            )
        ]
        # Seeking (the player's binary search is client-side, but the review
        # screen and search order by time within a transcript)
        indexes = [
            models.Index(fields=["transcript", "start_ms"], name="segment_time"),
        ]

    def __str__(self) -> str:
        return f"{self.transcript_id}#{self.index} @{self.start_ms}ms"

    def save(
        self,
        *,
        force_insert: bool | tuple[ModelBase, ...] = False,
        force_update: bool = False,
        using: str | None = None,
        update_fields: Iterable[str] | None = None,
    ) -> None:
        # Search reads `search_text`, so it follows the text on every save
        # (bulk_create callers fill it themselves: see the importer)
        self.search_text = search_form(self.text)
        if update_fields is not None and "text" in update_fields:
            update_fields = {*update_fields, "search_text"}
        super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )


class WordTiming(models.Model):
    """When one word of a pasuk is read in a טעמים reading (spec 50).

    `word_index` counts the words of the verse from 0, split on spaces with a
    maqaf-joined pair counted as one word (`tssite.transcripts.text.verse_words`).
    Only rows a person has `checked` are served to the page.
    """

    id = models.BigAutoField(primary_key=True)
    reading = models.ForeignKey(
        TeamimReading, related_name="word_timings", on_delete=models.CASCADE
    )
    book = models.ForeignKey(
        Book, related_name="word_timings", on_delete=models.CASCADE
    )
    chapter = models.PositiveIntegerField()
    verse = models.PositiveIntegerField()
    word_index = models.PositiveIntegerField()
    start_ms = models.PositiveIntegerField()
    end_ms = models.PositiveIntegerField()
    confidence = models.FloatField(null=True, blank=True)
    checked = models.BooleanField(default=False, db_default=False)
    # What made the row: "stub" (evenly spread, a placeholder), "whisper",
    # "import" (a file from an outside alignment run) or "manual"
    aligner = models.CharField(max_length=16, blank=True, default="", db_default="")

    class Meta:
        ordering = ["reading_id", "chapter", "verse", "word_index"]
        constraints = [
            models.UniqueConstraint(
                fields=["reading", "chapter", "verse", "word_index"],
                name="wordtiming_unique_word",
            )
        ]
        indexes = [
            models.Index(fields=["reading", "checked"], name="wordtiming_checked"),
        ]

    def __str__(self) -> str:
        return f"{self.reading_id} {self.chapter}:{self.verse} w{self.word_index}"


class PasukMarker(models.Model):
    """From this moment of a class the teacher is on this pasuk (spec 49)."""

    id = models.BigAutoField(primary_key=True)
    recording = models.ForeignKey(
        Recording, related_name="pasuk_markers", on_delete=models.CASCADE
    )
    book = models.ForeignKey(
        Book, related_name="pasuk_markers", on_delete=models.CASCADE
    )
    chapter = models.PositiveIntegerField()
    verse = models.PositiveIntegerField()
    start_ms = models.PositiveIntegerField()
    source = models.CharField(
        max_length=8,
        choices=Source.choices,
        default=Source.MANUAL,
        db_default=Source.MANUAL,
    )
    # A machine suggestion waits for a person; only confirmed markers are shown
    status = models.CharField(
        max_length=16,
        choices=MarkerStatus.choices,
        default=MarkerStatus.SUGGESTED,
        db_default=MarkerStatus.SUGGESTED,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())

    class Meta:
        ordering = ["recording_id", "start_ms"]
        indexes = [
            models.Index(fields=["recording", "start_ms"], name="marker_time"),
        ]

    def __str__(self) -> str:
        return f"{self.recording_id} {self.chapter}:{self.verse} @{self.start_ms}ms"


class RecordingChapter(models.Model):
    """A topic of a class, from `start_ms` (podcast chapters, spec 49)."""

    id = models.BigAutoField(primary_key=True)
    recording = models.ForeignKey(
        Recording, related_name="chapters", on_delete=models.CASCADE
    )
    start_ms = models.PositiveIntegerField()
    title_en = models.CharField(max_length=200, blank=True, default="", db_default="")
    title_he = models.CharField(max_length=200, blank=True, default="", db_default="")
    verse_ref = models.CharField(max_length=32, blank=True, default="", db_default="")
    source = models.CharField(
        max_length=8,
        choices=Source.choices,
        default=Source.MANUAL,
        db_default=Source.MANUAL,
    )
    status = models.CharField(
        max_length=16,
        choices=DraftStatus.choices,
        default=DraftStatus.DRAFT,
        db_default=DraftStatus.DRAFT,
    )

    class Meta:
        ordering = ["recording_id", "start_ms"]
        indexes = [
            models.Index(fields=["recording", "status"], name="chapter_status"),
        ]

    def __str__(self) -> str:
        return f"{self.recording_id} @{self.start_ms}ms {self.title_en}"


class ShiurNote(models.Model):
    """The five-line note sheet of a class (spec 49): a draft until published."""

    id = models.BigAutoField(primary_key=True)
    recording = models.OneToOneField(
        Recording, related_name="shiur_note", on_delete=models.CASCADE
    )
    # Five lines, one point each
    body = models.TextField(blank=True, default="", db_default="")
    status = models.CharField(
        max_length=16,
        choices=DraftStatus.choices,
        default=DraftStatus.DRAFT,
        db_default=DraftStatus.DRAFT,
    )
    # What drafted it: "outline" (from the chapters, no AI), an AI provider's
    # name, or "manual"
    drafted_by = models.CharField(max_length=32, blank=True, default="", db_default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True, db_default=Now())

    class Meta:
        ordering = ["recording_id"]

    def __str__(self) -> str:
        return f"Note on recording {self.recording_id} ({self.status})"
