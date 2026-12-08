"""Staff screens for Ask (spec 51): questions, answers to review, the passages
Ask searches, and the queue of questions sent to the teachers."""

from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest

from tssite.ask.models import Answer, Question, TeacherQuestion, TranscriptChunk


class AnswerInline(admin.StackedInline[Answer, Question]):
    model = Answer
    extra = 0
    fields = ["body", "citations", "sefaria_refs", "model", "flagged", "flag_note"]
    readonly_fields = ["body", "citations", "sefaria_refs", "model"]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin[Question]):
    list_display = ["text", "channel", "answer_status", "created_at"]
    list_filter = ["answer_status", "channel"]
    search_fields = ["text"]
    readonly_fields = ["user", "normalized_hash", "created_at"]
    inlines = [AnswerInline]


@admin.register(Answer)
class AnswerAdmin(admin.ModelAdmin[Answer]):
    """Reported answers (flagged) are reviewed here; a flagged answer is never
    reused from the cache."""

    list_display = ["body", "flagged", "model", "cost_centicents", "created_at"]
    list_filter = ["flagged", "model"]
    search_fields = ["body", "question__text"]
    readonly_fields = ["question", "citations", "sefaria_refs", "model", "created_at"]
    actions = ["clear_flag"]

    @admin.action(description="Reviewed: clear the report")
    def clear_flag(self, request: HttpRequest, queryset: QuerySet[Answer]) -> None:
        queryset.update(flagged=False)


@admin.register(TeacherQuestion)
class TeacherQuestionAdmin(admin.ModelAdmin[TeacherQuestion]):
    """The teachers' queue (S24). Assign a teacher; when a class answers the
    question, set the recording and the minute and mark it answered, and the
    learner is emailed (never on שבת or יום טוב)."""

    list_display = [
        "question",
        "status",
        "assigned_to",
        "answer_recording",
        "notified_at",
    ]
    list_filter = ["status", "assigned_to"]
    list_editable = ["status"]
    search_fields = ["question__text"]
    raw_id_fields = ["question", "answer_recording"]
    readonly_fields = ["notified_at", "created_at"]


@admin.register(TranscriptChunk)
class TranscriptChunkAdmin(admin.ModelAdmin[TranscriptChunk]):
    list_display = ["recording", "start_ms", "end_ms", "published", "source"]
    list_filter = ["published", "language"]
    search_fields = ["search_text", "source"]
    raw_id_fields = ["recording"]
    readonly_fields = ["search_text", "created_at"]
    actions = ["publish", "unpublish"]

    @admin.action(description="Reviewed: let Ask search these passages")
    def publish(
        self, request: HttpRequest, queryset: QuerySet[TranscriptChunk]
    ) -> None:
        queryset.update(published=True)

    @admin.action(description="Hide these passages from Ask")
    def unpublish(
        self, request: HttpRequest, queryset: QuerySet[TranscriptChunk]
    ) -> None:
        queryset.update(published=False)
