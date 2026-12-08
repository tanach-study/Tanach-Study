"""What each signed-in learner has done: where they stopped, what they learned
and on which days.

Every row belongs to one user and is deleted with them. None of it is ever
shown on a public (cached) page: it is read and written only under /accounts/.
"""

import datetime
import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Now
from django.utils import timezone

from tssite.content.api import QuizQuestion
from tssite.library.api import Book, Unit
from tssite.media.api import Recording, TeamimReading
from tssite.schedules.api import Calendar


class RecordingPosition(models.Model):
    """Where a learner stopped in one recording, and how far they ever got."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="recording_positions",
        on_delete=models.CASCADE,
    )
    recording = models.ForeignKey(
        Recording, related_name="positions", on_delete=models.CASCADE
    )
    position_seconds = models.PositiveIntegerField(default=0)
    duration_seconds = models.PositiveIntegerField(default=0)
    # The furthest point ever reached, for "hours listened"
    furthest_seconds = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "recording"], name="one_position_per_user_recording"
            )
        ]
        indexes = [models.Index(fields=["user", "-updated_at"])]

    def __str__(self) -> str:
        return f"{self.user_id} at {self.position_seconds}s of {self.recording_id}"


class UnitCompletion(models.Model):
    """One "mark learned" of a unit (a perek). Append-only: the number of rows
    for a user and unit is how many times they learned it."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="unit_completions",
        on_delete=models.CASCADE,
    )
    unit = models.ForeignKey(Unit, related_name="completions", on_delete=models.CASCADE)
    # The recording the learner was on when they marked it, if any
    recording = models.ForeignKey(
        Recording,
        related_name="completions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    completed_at = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["user", "unit"])]
        ordering = ["completed_at", "id"]

    def __str__(self) -> str:
        return f"{self.user_id} learned unit {self.unit_id} at {self.completed_at}"


class LearningDay(models.Model):
    """A day (in the learner's own time zone) on which they learned.

    A day counts toward a streak once the learner has listened for a minute or
    marked something learned; the counters are kept so it can get there in
    steps.
    """

    COUNTS_AFTER_SECONDS = 60

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="learning_days",
        on_delete=models.CASCADE,
    )
    day = models.DateField()
    listened_seconds = models.PositiveIntegerField(default=0)
    units_learned = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "day"], name="one_row_per_day")
        ]
        ordering = ["day"]

    def __str__(self) -> str:
        return f"{self.user_id} on {self.day}"

    @property
    def counts(self) -> bool:
        return (
            self.units_learned > 0 or self.listened_seconds >= self.COUNTS_AFTER_SECONDS
        )


def _new_token() -> uuid.UUID:
    return uuid.uuid4()


class LearnerSettings(models.Model):
    """A learner's time zone and their daily email reminder."""

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="learner_settings",
        on_delete=models.CASCADE,
    )
    # An IANA name (America/New_York), from the browser
    timezone = models.CharField(max_length=64, default="UTC")
    reminder_enabled = models.BooleanField(default=False)
    # Local time of day in `timezone`
    reminder_time = models.TimeField(default=datetime.time(7, 0))
    last_reminder_on = models.DateField(null=True, blank=True)
    # In every reminder's unsubscribe link; works without signing in
    unsubscribe_token = models.UUIDField(default=_new_token, unique=True)
    # Release 2: the holiday calendar the learner keeps (second day of yom tov)
    calendar = models.CharField(
        max_length=16,
        choices=Calendar.choices,
        default=Calendar.DIASPORA,
        db_default=Calendar.DIASPORA,
    )

    # Release 3: a daily WhatsApp message and a weekly email. Off until the
    # learner turns them on; the number is E.164 ("+14155550123").
    whatsapp_number = models.CharField(
        max_length=20, blank=True, default="", db_default=""
    )
    whatsapp_opt_in_at = models.DateTimeField(null=True, blank=True)
    whatsapp_enabled = models.BooleanField(default=False, db_default=False)
    # Local time of day in `timezone`
    whatsapp_time = models.TimeField(
        default=datetime.time(7, 30), db_default=datetime.time(7, 30)
    )
    last_whatsapp_on = models.DateField(null=True, blank=True)
    weekly_email_enabled = models.BooleanField(default=False, db_default=False)
    last_weekly_email_on = models.DateField(null=True, blank=True)
    # N2: the Friday-morning email of the week's printable packet (opt-in; also
    # needs settings.FRIDAY_PACKET_ENABLED)
    friday_packet_enabled = models.BooleanField(default=False, db_default=False)
    last_friday_packet_on = models.DateField(null=True, blank=True)

    # Release 5: the language of the interface (the page's own /he/ address wins
    # for public pages; this is for the learner's own pages) and how they like
    # the text of a perek (validated on read by `tssite.progress.prefs.TextPrefs`)
    ui_language = models.CharField(
        max_length=2,
        choices=[("en", "English"), ("he", "עברית")],
        default="en",
        db_default="en",
    )
    text_prefs = models.JSONField(default=dict, blank=True, db_default={})

    # Release 12 (spec 75): a daily text by SMS (D-37) or Telegram (D-40), both off
    # until the learner links them. The number is E.164, verified by a code.
    sms_number = models.CharField(max_length=20, blank=True, default="", db_default="")
    sms_opt_in_at = models.DateTimeField(null=True, blank=True)
    sms_enabled = models.BooleanField(default=False, db_default=False)
    sms_time = models.TimeField(
        default=datetime.time(7, 30), db_default=datetime.time(7, 30)
    )
    last_sms_on = models.DateField(null=True, blank=True)
    telegram_chat_id = models.CharField(
        max_length=32, blank=True, default="", db_default=""
    )
    telegram_enabled = models.BooleanField(default=False, db_default=False)
    telegram_time = models.TimeField(
        default=datetime.time(7, 30), db_default=datetime.time(7, 30)
    )
    last_telegram_on = models.DateField(null=True, blank=True)

    class Meta:
        verbose_name_plural = "learner settings"

    def __str__(self) -> str:
        return f"Settings of {self.user_id}"


class ContinuousPlayback(models.Model):
    """Where a learner stopped in the continuous טעמים reading (all of Tanach
    in order): one row per learner, so the phone and the computer agree."""

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="continuous_playback",
        on_delete=models.CASCADE,
    )
    reading = models.ForeignKey(
        TeamimReading,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    position_seconds = models.FloatField(default=0, db_default=0)
    # all | sefer:<slug> | torah | neviim | ketuvim
    scope = models.CharField(max_length=64, default="all", db_default="all")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return (
            f"{self.user_id} at {self.position_seconds}s of reading {self.reading_id}"
        )


def _new_feed_token() -> uuid.UUID:
    return uuid.uuid4()


class Playlist(models.Model):
    """A learner's own podcast (spec 55's model, built with spec 58): recordings
    in the order they choose, optionally paced N a learning day from a date, in
    any podcast app through a private feed (/feeds/podcast/playlist/<token>)."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="playlists", on_delete=models.CASCADE
    )
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")
    # The private feed's secret; replaceable
    feed_token = models.UUIDField(default=_new_feed_token, unique=True)
    # None: every item at once; N: N items a learning day from start_date
    pace_per_day = models.PositiveSmallIntegerField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return self.title


class PlaylistItem(models.Model):
    """One recording in a playlist, at its place (`sort`, from 0)."""

    id = models.BigAutoField(primary_key=True)
    playlist = models.ForeignKey(
        Playlist, related_name="items", on_delete=models.CASCADE
    )
    recording = models.ForeignKey(
        Recording, related_name="playlist_items", on_delete=models.CASCADE
    )
    sort = models.IntegerField()
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort"]
        constraints = [
            models.UniqueConstraint(
                fields=["playlist", "sort"], name="one_item_per_playlist_place"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.playlist_id}#{self.sort}"


class HighlightColour(models.TextChoices):
    YELLOW = "yellow", "Yellow"
    GREEN = "green", "Green"
    BLUE = "blue", "Blue"
    PINK = "pink", "Pink"


class Note(models.Model):
    """A learner's own note on a passage of a perek (spec 56).

    The passage is `verse_start`..`verse_end` of `chapter`, optionally narrowed
    to words (0-based word indexes of the first and last verse). A note may also
    pin a moment in a class (`recording`, `at_ms`). An empty body is a bookmark
    (S6). Private: shown only under /accounts/ and deleted with the user.
    """

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="notes", on_delete=models.CASCADE
    )
    book = models.ForeignKey(Book, related_name="+", on_delete=models.CASCADE)
    chapter = models.PositiveSmallIntegerField()
    verse_start = models.PositiveSmallIntegerField()
    verse_end = models.PositiveSmallIntegerField()
    word_start = models.PositiveSmallIntegerField(null=True, blank=True)
    word_end = models.PositiveSmallIntegerField(null=True, blank=True)
    recording = models.ForeignKey(
        Recording,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    at_ms = models.PositiveIntegerField(null=True, blank=True)
    body = models.TextField(blank=True, default="", db_default="")
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())
    updated_at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        ordering = ["book_id", "chapter", "verse_start", "word_start", "id"]
        indexes = [
            models.Index(fields=["user", "book", "chapter"], name="note_user_perek")
        ]

    def __str__(self) -> str:
        return f"Note {self.pk} of {self.user_id} on {self.book_id} {self.chapter}"


class Highlight(models.Model):
    """A learner's highlight of one verse, or of words in it (spec 56). A
    selection across verses is saved as one row per verse. Private."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="highlights", on_delete=models.CASCADE
    )
    book = models.ForeignKey(Book, related_name="+", on_delete=models.CASCADE)
    chapter = models.PositiveSmallIntegerField()
    verse = models.PositiveSmallIntegerField()
    # 0-based word indexes in the verse; both null is the whole verse
    word_start = models.PositiveSmallIntegerField(null=True, blank=True)
    word_end = models.PositiveSmallIntegerField(null=True, blank=True)
    colour = models.CharField(
        max_length=8,
        choices=HighlightColour.choices,
        default=HighlightColour.YELLOW,
        db_default=HighlightColour.YELLOW,
    )
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        ordering = ["book_id", "chapter", "verse", "word_start", "id"]
        indexes = [
            models.Index(
                fields=["user", "book", "chapter"], name="highlight_user_perek"
            )
        ]

    def __str__(self) -> str:
        return f"Highlight {self.pk} of {self.user_id} on {self.book_id} {self.chapter}:{self.verse}"


class ReviewResult(models.TextChoices):
    GOOD = "good", "Got it"
    AGAIN = "again", "Again"


class ReviewItem(models.Model):
    """When a learner next reviews a perek they learned (S27, spec 62).

    Marking a perek learned on `learned_on` (the learner's local date) makes it
    due a week later, then a month after learning; "again" brings it back in
    two days. `due_on` null means the reviews are done. Dates that fall on שבת
    or יום טוב move to the next learning day. Private, deleted with the user.
    """

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="review_items", on_delete=models.CASCADE
    )
    unit = models.ForeignKey(Unit, related_name="+", on_delete=models.CASCADE)
    learned_on = models.DateField(null=True, blank=True)
    due_on = models.DateField(null=True, blank=True)
    interval_days = models.PositiveSmallIntegerField(default=7, db_default=7)
    reps = models.PositiveSmallIntegerField(default=0, db_default=0)
    last_result = models.CharField(
        max_length=8, choices=ReviewResult.choices, null=True, blank=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "unit"], name="review_one_per_unit")
        ]
        indexes = [models.Index(fields=["user", "due_on"], name="review_user_due")]

    def __str__(self) -> str:
        return f"{self.user_id} reviews {self.unit_id} on {self.due_on}"


class QuizAttempt(models.Model):
    """A signed-in learner's answer to one quiz question (spec 63), graded on
    the server. Private, deleted with the user; never shown as a score to
    anyone else (no leaderboard)."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="quiz_attempts", on_delete=models.CASCADE
    )
    question = models.ForeignKey(
        QuizQuestion, related_name="+", on_delete=models.CASCADE
    )
    correct = models.BooleanField(default=False, db_default=False)
    at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        indexes = [models.Index(fields=["user", "at"], name="quizattempt_user_at")]

    def __str__(self) -> str:
        return f"{self.user_id} on {self.question_id}: {self.correct}"
