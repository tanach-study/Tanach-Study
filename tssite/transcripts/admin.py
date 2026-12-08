"""Admin for transcripts: the list with a status filter and the lines read-only,
the review screen (spec 47, second half: Transcripts > Review), and the
timings, markers, chapters and notes.

The review screen is staff only, never cached (it is under /admin/), and off
unless TRANSCRIPT_REVIEW_ENABLED is on. Who may publish is decision C-3: see
`tssite.transcripts.review`.
"""

import json

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import QuerySet
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import URLPattern, path, reverse
from django.views.decorators.http import require_POST

from tssite.core.files import playable_url
from tssite.transcripts import markers, review, sheets
from tssite.transcripts.models import (
    DraftStatus,
    MarkerStatus,
    PasukMarker,
    RecordingChapter,
    ShiurNote,
    Transcript,
    TranscriptSegment,
    TranscriptStatus,
    WordTiming,
)
from tssite.transcripts.text import clock, parse_clock


def _staff_user(request: HttpRequest) -> User:
    if not settings.TRANSCRIPT_REVIEW_ENABLED:
        raise Http404
    user = request.user
    if not isinstance(user, User) or not review.is_staff(user):
        raise PermissionDenied
    return user


def _label(transcript: Transcript) -> str:
    recording = transcript.recording
    teacher = recording.teacher
    name = f" ({teacher.fname} {teacher.lname})".replace("  ", " ") if teacher else ""
    return f"{recording.part.unit}{name}"


def _found(recording_id: int) -> Transcript:
    transcript = review.transcript_for_review(recording_id)
    if transcript is None:
        raise Http404
    return transcript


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

    # The review screen

    def changelist_view(
        self, request: HttpRequest, extra_context: dict[str, object] | None = None
    ) -> HttpResponse:
        context = {
            **(extra_context or {}),
            "review_enabled": settings.TRANSCRIPT_REVIEW_ENABLED,
        }
        return super().changelist_view(request, context)

    def get_urls(self) -> list[URLPattern]:
        wrap = self.admin_site.admin_view
        return [
            path("review/", wrap(self.review_list), name="transcript_review_list"),
            path(
                "review/<int:recording_id>/",
                wrap(self.review_screen),
                name="transcript_review",
            ),
            path(
                "review/<int:recording_id>/lines/",
                wrap(require_POST(self.review_save)),
                name="transcript_review_save",
            ),
            path(
                "review/<int:recording_id>/markers/",
                wrap(require_POST(self.review_markers)),
                name="transcript_review_markers",
            ),
            path(
                "review/<int:recording_id>/chapters/",
                wrap(require_POST(self.review_chapters)),
                name="transcript_review_chapters",
            ),
            path(
                "review/<int:recording_id>/note/",
                wrap(require_POST(self.review_note)),
                name="transcript_review_note",
            ),
            path(
                "review/<int:recording_id>/<str:decision>/",
                wrap(require_POST(self.review_decide)),
                name="transcript_review_decide",
            ),
            *super().get_urls(),
        ]

    def review_list(self, request: HttpRequest) -> HttpResponse:
        """The transcripts to check, by status and sefer."""
        user = _staff_user(request)
        status = request.GET.get("status", TranscriptStatus.MACHINE)
        if status not in {*TranscriptStatus.values, "all"}:
            status = TranscriptStatus.MACHINE
        sefer = request.GET.get("sefer", "").strip()[:64]
        queryset = review.review_queue("" if status == "all" else status, sefer)
        page = Paginator(queryset, 50).get_page(request.GET.get("page"))
        transcripts = list(page.object_list)
        counts = review.line_counts([t.pk for t in transcripts])
        rows = [
            {
                "transcript": t,
                "label": _label(t),
                "lines": counts.get(t.pk, 0),
                "length": clock(t.duration_ms or 0) if t.duration_ms else "",
                "url": reverse("admin:transcript_review", args=[t.recording_id]),
            }
            for t in transcripts
        ]
        context = {
            **self.admin_site.each_context(request),
            "title": "Review transcripts",
            "rows": rows,
            "page": page,
            "status": status,
            "sefer": sefer,
            "statuses": [("all", "All"), *TranscriptStatus.choices],
            "can_publish": review.can_publish(user),
        }
        return TemplateResponse(
            request, "admin/tssite/transcript/review_list.html", context
        )

    def review_screen(self, request: HttpRequest, recording_id: int) -> HttpResponse:
        """One transcript: the audio, every line editable, and publish."""
        user = _staff_user(request)
        transcript = _found(recording_id)
        recording = transcript.recording
        lines = [
            {
                "start_ms": s.start_ms,
                "end_ms": s.end_ms,
                "text": s.text,
                "speaker": s.speaker,
                "verse_ref": s.verse_ref,
            }
            for s in transcript.segments.order_by("index")
        ]
        context = {
            **self.admin_site.each_context(request),
            "title": f"Review: {_label(transcript)}",
            "transcript": transcript,
            "label": _label(transcript),
            "audio": playable_url(recording.audio, recording.audio_url),
            "editor": {
                "lines": lines,
                "version": review.version(transcript),
                "save": reverse("admin:transcript_review_save", args=[recording_id]),
                "editable": review.can_edit(user, transcript),
            },
            "can_publish": review.can_publish(user),
            "list_url": reverse("admin:transcript_review_list"),
            **self._sheet_context(transcript),
        }
        return TemplateResponse(request, "admin/tssite/transcript/review.html", context)

    def _sheet_context(self, transcript: Transcript) -> dict[str, object]:
        """Pasuk markers, chapters and the note sheet (spec 49)."""
        recording = transcript.recording
        found = list(
            PasukMarker.objects.filter(recording=recording).order_by("start_ms", "id")
        )
        chapters = list(
            RecordingChapter.objects.filter(recording=recording).order_by("start_ms")
        )
        note = ShiurNote.objects.filter(recording=recording).first()
        return {
            "markers": [{"marker": m, "clock": clock(m.start_ms)} for m in found],
            "markers_suggested": sum(
                1 for m in found if m.status == MarkerStatus.SUGGESTED
            ),
            "perek": markers.recording_chapter(recording) or "",
            "chapters": [{"chapter": c, "clock": clock(c.start_ms)} for c in chapters],
            "chapters_published": any(
                c.status == DraftStatus.PUBLISHED for c in chapters
            ),
            "blank_chapters": range(3),
            "note": note,
        }

    def _back(self, recording_id: int, anchor: str) -> HttpResponse:
        url = reverse("admin:transcript_review", args=[recording_id])
        return redirect(f"{url}#{anchor}")

    def review_markers(self, request: HttpRequest, recording_id: int) -> HttpResponse:
        """Suggest from the transcript, mark a pasuk here, confirm or remove."""
        user = _staff_user(request)
        transcript = _found(recording_id)
        recording = transcript.recording
        action = request.POST.get("action", "")
        reviewer = review.can_publish(user)
        if action == "suggest":
            count = markers.store_suggestions(transcript)
            self.message_user(request, f"{count} pasuk markers suggested.")
        elif action == "add":
            chapter = request.POST.get("chapter", "").strip()
            verse = request.POST.get("verse", "").strip()
            start = parse_clock(request.POST.get("start", ""))
            if not (chapter.isdecimal() and verse.isdecimal()) or start is None:
                self.message_user(
                    request, "Give the perek, the pasuk and a time.", messages.ERROR
                )
            else:
                markers.add_marker(
                    recording, int(chapter), int(verse), start, user, confirmed=reviewer
                )
                self.message_user(
                    request, f"Marked {chapter}:{verse} at {clock(start)}."
                )
        elif action in {"confirm", "confirm-all", "delete"}:
            chosen = PasukMarker.objects.filter(recording=recording)
            if action != "confirm-all":
                chosen = chosen.filter(pk=request.POST.get("marker") or 0)
            if action == "delete":
                if not reviewer:
                    chosen = chosen.filter(status=MarkerStatus.SUGGESTED)
                count, _ = chosen.delete()
                self.message_user(request, f"{count} removed.")
            elif not reviewer:
                self.message_user(
                    request,
                    "Only a transcript reviewer can confirm markers (C-3).",
                    messages.ERROR,
                )
            else:
                count = chosen.update(status=MarkerStatus.CONFIRMED)
                self.message_user(request, f"{count} confirmed.")
        else:
            raise Http404
        return self._back(recording_id, "trv-markers")

    def review_chapters(self, request: HttpRequest, recording_id: int) -> HttpResponse:
        """Save the chapters (as drafts), or publish or unpublish them."""
        user = _staff_user(request)
        transcript = _found(recording_id)
        recording = transcript.recording
        action = request.POST.get("action", "save")
        if action in {"publish", "unpublish"}:
            if not review.can_publish(user):
                self.message_user(
                    request,
                    "Only a transcript reviewer can publish chapters (C-3).",
                    messages.ERROR,
                )
            else:
                status = (
                    DraftStatus.PUBLISHED if action == "publish" else DraftStatus.DRAFT
                )
                count = sheets.set_chapters_status(recording, status)
                self.message_user(request, f"{count} chapters {action}ed.")
            return self._back(recording_id, "trv-chapters")
        starts = request.POST.getlist("start")
        english = request.POST.getlist("title_en")
        hebrew = request.POST.getlist("title_he")
        items: list[sheets.ChapterEdit] = []
        for start_text, title_en, title_he in zip(
            starts, english, hebrew, strict=False
        ):
            if not (title_en.strip() or title_he.strip()):
                continue
            start = parse_clock(start_text)
            if start is None:
                self.message_user(
                    request,
                    f'"{start_text}" is not a time like 12:05. Nothing was saved.',
                    messages.ERROR,
                )
                return self._back(recording_id, "trv-chapters")
            items.append(sheets.ChapterEdit(start, title_en, title_he))
        count = sheets.replace_chapters(recording, items)
        self.message_user(request, f"{count} chapters saved as drafts.")
        return self._back(recording_id, "trv-chapters")

    def review_note(self, request: HttpRequest, recording_id: int) -> HttpResponse:
        """Save, draft (outline, no AI), publish or unpublish the note sheet."""
        user = _staff_user(request)
        transcript = _found(recording_id)
        recording = transcript.recording
        action = request.POST.get("action", "save")
        if action == "save":
            sheets.save_note(recording, request.POST.get("body", ""))
            self.message_user(request, "Note saved as a draft.")
        elif action == "draft":
            note = sheets.draft_note(transcript, sheets.OutlineDrafter(), replace=True)
            self.message_user(
                request,
                "Drafted from the chapters and markers."
                if note
                else "The note is published; unpublish it first.",
                messages.SUCCESS if note else messages.ERROR,
            )
        elif action in {"publish", "unpublish"}:
            if not review.can_publish(user):
                self.message_user(
                    request,
                    "Only a transcript reviewer can publish the note (C-3).",
                    messages.ERROR,
                )
            else:
                status = (
                    DraftStatus.PUBLISHED if action == "publish" else DraftStatus.DRAFT
                )
                done = sheets.set_note_status(recording, status, user)
                self.message_user(
                    request,
                    f"Note {action}ed." if done else "Write the note first.",
                    messages.SUCCESS if done else messages.ERROR,
                )
        else:
            raise Http404
        return self._back(recording_id, "trv-note")

    def review_save(self, request: HttpRequest, recording_id: int) -> HttpResponse:
        """POST {"version": "...", "lines": [...]} from the editor; JSON back."""
        user = _staff_user(request)
        transcript = _found(recording_id)
        try:
            payload = json.loads(request.body or b"{}")
        except ValueError:
            return JsonResponse({"error": "not JSON"}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({"error": "not an object"}, status=400)
        try:
            lines = review.parse_lines(payload.get("lines"))
            saved = review.save_lines(
                transcript, lines, user, str(payload.get("version", ""))
            )
        except review.Conflict as error:
            return JsonResponse({"error": str(error)}, status=409)
        except review.ReviewError as error:
            return JsonResponse({"error": str(error)}, status=400)
        except review.NotAllowed as error:
            return JsonResponse({"error": str(error)}, status=403)
        return JsonResponse(
            {
                "version": review.version(saved),
                "status": saved.status,
                "status_label": saved.get_status_display(),
                "lines": len(lines),
            }
        )

    def review_decide(
        self, request: HttpRequest, recording_id: int, decision: str
    ) -> HttpResponse:
        """Publish or unpublish (form POST from the screen)."""
        user = _staff_user(request)
        transcript = _found(recording_id)
        try:
            if decision == "publish":
                review.publish(transcript, user)
                self.message_user(
                    request,
                    "Published: the player, search and feeds can show it now.",
                )
            elif decision == "unpublish":
                review.unpublish(transcript, user)
                self.message_user(request, "Unpublished: hidden from the public.")
            else:
                raise Http404
        except (review.NotAllowed, review.ReviewError) as error:
            self.message_user(request, str(error), messages.ERROR)
        return redirect("admin:transcript_review", recording_id=recording_id)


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
