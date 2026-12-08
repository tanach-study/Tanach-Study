"""Release 8's tables (spec 51): what Ask searches, what was asked and answered,
and the questions forwarded to our teachers.

`TranscriptChunk` is a short, timed passage of a class transcript (about 30 to
60 seconds). Release 7's `Transcript` model (spec 46, PR N3) is not on this
branch yet, so a chunk points straight at its `Recording` and keeps a nullable
`transcript_id` for the link once N3 is merged. Only `published` chunks (a
person has reviewed the transcript, C-3) are ever searched or quoted.

On PostgreSQL the migration also adds `search_vector`, a generated tsvector
over `search_text`, with a GIN index. The model does not declare it (SQLite has
no such column); `tssite.ask.retrieve.PostgresRetriever` queries it in SQL.

Personal data: a signed-in learner's questions keep a link to the account; when
the account is deleted the link goes (SET_NULL) and the text is wiped
(`wipe_question_texts`), so only a count stays.
"""

from django.conf import settings
from django.db import models
from django.db.models.functions import Now
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from tssite.media.api import Recording
from tssite.people.api import Teacher


class TranscriptChunk(models.Model):
    id = models.BigAutoField(primary_key=True)
    recording = models.ForeignKey(
        Recording, related_name="transcript_chunks", on_delete=models.CASCADE
    )
    # Release 7's Transcript row, once it exists (N3); no constraint until then
    transcript_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    start_ms = models.PositiveIntegerField()
    end_ms = models.PositiveIntegerField()
    text = models.TextField()
    # `normalize.search_text(text)`: no ניקוד or טעמים, lower case
    search_text = models.TextField(blank=True, default="", db_default="")
    language = models.CharField(max_length=8, blank=True, default="", db_default="")
    # Machine drafts stay hidden until a person has reviewed the transcript (C-3)
    published = models.BooleanField(default=False, db_default=False, db_index=True)
    # Where the passage came from ("pilot-json:shoftim-06.json", "transcript:12")
    source = models.CharField(max_length=256, blank=True, default="", db_default="")
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        ordering = ["recording_id", "start_ms"]
        indexes = [
            models.Index(fields=["recording", "start_ms"], name="ask_chunk_at"),
        ]

    def __str__(self) -> str:
        return f"recording {self.recording_id} at {self.start_ms // 1000}s"


class Question(models.Model):
    class Channel(models.TextChoices):
        WEB = "web", "Web"
        WHATSAPP = "whatsapp", "WhatsApp"
        CONNECTOR = "connector", "AI connector"

    class Status(models.TextChoices):
        ANSWERED = "answered", "Answered"
        NO_MATCH = "no_match", "No class answers it yet"
        FORWARDED = "forwarded", "Sent to the teachers"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="ask_questions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    channel = models.CharField(
        max_length=16,
        choices=Channel.choices,
        default=Channel.WEB,
        db_default=Channel.WEB,
    )
    text = models.TextField(blank=True, default="", db_default="")
    normalized_hash = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(db_default=Now(), db_index=True)
    answer_status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.NO_MATCH,
        db_default=Status.NO_MATCH,
    )

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return self.text[:80] or f"question {self.pk}"


class Answer(models.Model):
    id = models.BigAutoField(primary_key=True)
    question = models.ForeignKey(
        Question, related_name="answers", on_delete=models.CASCADE
    )
    body = models.TextField()
    # [{recording_id, start_ms, end_ms, quote}, ...]
    citations = models.JSONField(default=list, blank=True, db_default=[])
    # ["Shoftim 6:11", ...]: the exact texts shown under the answer (J38e)
    sefaria_refs = models.JSONField(default=list, blank=True, db_default=[])
    # Which model wrote it ("fake" in tests); empty for a cached copy
    model = models.CharField(max_length=128, blank=True, default="", db_default="")
    # What it cost, in hundredths of a cent, for the daily budget cap (D-18)
    cost_centicents = models.PositiveIntegerField(default=0, db_default=0)
    created_at = models.DateTimeField(db_default=Now(), db_index=True)
    # "Report this answer": staff review flagged answers, which are never reused
    flagged = models.BooleanField(default=False, db_default=False, db_index=True)
    flag_note = models.TextField(blank=True, default="", db_default="")

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return self.body[:80]


class TeacherQuestion(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ASSIGNED = "assigned", "Assigned"
        ANSWERED = "answered", "Answered"
        DECLINED = "declined", "Declined"

    id = models.BigAutoField(primary_key=True)
    question = models.OneToOneField(
        Question, related_name="teacher_question", on_delete=models.CASCADE
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
        db_default=Status.OPEN,
        db_index=True,
    )
    assigned_to = models.ForeignKey(
        Teacher,
        related_name="ask_questions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    # The class (and minute) where a teacher answered it
    answer_recording = models.ForeignKey(
        Recording,
        related_name="answers_teacher_questions",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    answer_start_ms = models.PositiveIntegerField(null=True, blank=True)
    # When the learner was emailed the answer (never on שבת or יום טוב)
    notified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        ordering = ["status", "-created_at"]

    def __str__(self) -> str:
        return f"{self.get_status_display()}: {self.question}"


@receiver(pre_delete, sender=settings.AUTH_USER_MODEL)
def wipe_question_texts(
    sender: type[models.Model], instance: models.Model, **kwargs: object
) -> None:
    """Deleting an account wipes the text of its questions (the rows stay, with
    no user, as a count; the foreign key is SET_NULL)."""
    Question.objects.filter(user_id=instance.pk).update(text="")
