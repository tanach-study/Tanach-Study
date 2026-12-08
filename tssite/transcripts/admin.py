"""Admin for transcripts: the list with a status filter and the lines read-only
(editing is the review screen's job, spec 47), and the timings, markers,
chapters and notes."""

from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest

from tssite.transcripts.models import (
    PasukMarker,
    RecordingChapter,
    ShiurNote,
    Transcript,
    TranscriptSegment,
    WordTiming,
)


class SegmentInline(admin.TabularInline[TranscriptSegment, Transcript]):
    model = TranscriptSegment
    fields = ("index", "start_ms", "end_ms", "language", "speaker", "text")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = False
    max_num = 0

    def has_add_permission(
        self, request: HttpRequest, obj: Transcript | None = None
    ) -> bool:
        return False


@admin.register(Transcript)
class TranscriptAdmin(admin.ModelAdmin[Transcript]):
    list_display = ("recording", "status", "pipeline", "model_version", "updated_at")
    list_filter = ("status", "pipeline")
    search_fields = ("recording__part__unit__book__slug", "source_key")
    raw_id_fields = ("recording",)
    readonly_fields = ("reviewed_by", "reviewed_at", "created_at", "updated_at")
    inlines = [SegmentInline]


@admin.register(WordTiming)
class WordTimingAdmin(admin.ModelAdmin[WordTiming]):
    list_display = (
        "reading",
        "chapter",
        "verse",
        "word_index",
        "start_ms",
        "end_ms",
        "aligner",
        "checked",
    )
    list_filter = ("checked", "aligner")
    raw_id_fields = ("reading", "book")
    actions = ["mark_checked", "mark_unchecked"]

    @admin.action(description="Mark checked (served to the page)")
    def mark_checked(
        self, request: HttpRequest, queryset: QuerySet[WordTiming]
    ) -> None:
        stub = queryset.filter(aligner="stub").count()
        count = queryset.exclude(aligner="stub").update(checked=True)
        self.message_user(request, f"{count} timings checked.")
        if stub:
            self.message_user(
                request,
                f"{stub} stub timings were left unchecked: the stub aligner only "
                "spreads the words evenly, so they are never served.",
                messages.WARNING,
            )

    @admin.action(description="Mark unchecked")
    def mark_unchecked(
        self, request: HttpRequest, queryset: QuerySet[WordTiming]
    ) -> None:
        self.message_user(request, f"{queryset.update(checked=False)} unchecked.")


@admin.register(PasukMarker)
class PasukMarkerAdmin(admin.ModelAdmin[PasukMarker]):
    list_display = ("recording", "chapter", "verse", "start_ms", "source", "status")
    list_filter = ("status", "source")
    raw_id_fields = ("recording", "book", "created_by")


@admin.register(RecordingChapter)
class RecordingChapterAdmin(admin.ModelAdmin[RecordingChapter]):
    list_display = ("recording", "start_ms", "title_en", "title_he", "status")
    list_filter = ("status", "source")
    raw_id_fields = ("recording",)


@admin.register(ShiurNote)
class ShiurNoteAdmin(admin.ModelAdmin[ShiurNote]):
    list_display = ("recording", "status", "drafted_by", "updated_at")
    list_filter = ("status",)
    raw_id_fields = ("recording", "reviewed_by")
