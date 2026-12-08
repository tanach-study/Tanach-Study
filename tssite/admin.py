import datetime
import uuid
import zoneinfo

from django.conf import settings
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import QuerySet
from django.forms import BaseModelFormSet, CharField, ModelForm, Textarea, TextInput
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import URLPattern, path, reverse
from django.utils import timezone
from django.utils.html import format_html

import tssite.ask.admin
import tssite.content.admin
import tssite.images.admin  # noqa: F401  (registers the picture admin)
import tssite.media.dubbing_admin
import tssite.progress.admin  # noqa: F401  (registers Release 11 admin, spec 69)
from tssite.catalog.api import lesson_label, lesson_path, lessons_by_id
from tssite.content.api import Language, Status, whatsapp_text
from tssite.media.api import create_transcoder_job, normalize_topics
from tssite.models import (
    Book,
    BookGroup,
    BookIntro,
    Corpus,
    DailyPost,
    DiscussionPrompt,
    ExternalLink,
    ExternalResource,
    Flashcard,
    InboundMessage,
    LearnerSettings,
    LearningDay,
    MediaStatus,
    OutboundMessage,
    Part,
    PerekSummary,
    Quiz,
    QuizQuestion,
    Recap,
    Recording,
    RecordingPosition,
    Schedule,
    ScheduleFollow,
    SchedulePause,
    Series,
    Sponsor,
    Teacher,
    TeamimReading,
    Unit,
    UnitCompletion,
    Video,
    VideoLink,
)
from tssite.schedules.api import DayKind, local_today, schedule_day
from tssite.transcripts import admin as _transcripts_admin  # noqa: F401  (registers it)


@admin.register(Sponsor)
class SponsorAdmin(admin.ModelAdmin[Sponsor]):
    search_fields = ["text"]


@admin.register(Corpus)
class CorpusAdmin(admin.ModelAdmin[Corpus]):
    list_display = ["key", "title", "sequence", "sponsor"]
    autocomplete_fields = ["sponsor"]


@admin.register(BookGroup)
class BookGroupAdmin(admin.ModelAdmin[BookGroup]):
    list_display = ["corpus", "slug", "title", "sequence"]
    list_filter = ["corpus"]
    search_fields = ["slug", "title"]
    autocomplete_fields = ["sponsor"]


@admin.register(Book)
class BookAdmin(admin.ModelAdmin[Book]):
    list_display = ["slug", "title", "group", "sequence"]
    list_filter = ["group__corpus"]
    list_select_related = ["group", "group__corpus"]
    search_fields = ["slug", "title"]
    autocomplete_fields = ["sponsor"]


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin[Unit]):
    list_display = ["slug", "title", "book", "sequence"]
    list_filter = ["book__group__corpus"]
    list_select_related = ["book"]
    search_fields = ["slug", "title", "book__slug"]
    autocomplete_fields = ["sponsor"]
    raw_id_fields = ["book"]


@admin.register(Part)
class PartAdmin(admin.ModelAdmin[Part]):
    list_display = ["__str__", "title", "sequence"]
    list_select_related = ["unit", "unit__book"]
    search_fields = ["slug", "title", "unit__slug", "unit__book__slug"]
    autocomplete_fields = ["sponsor"]
    raw_id_fields = ["unit"]


@admin.register(Series)
class SeriesAdmin(admin.ModelAdmin[Series]):
    list_display = ["corpus", "slug", "title", "sequence"]
    list_filter = ["corpus"]
    autocomplete_fields = ["sponsor"]


class TeamimReadingInline(admin.TabularInline[TeamimReading, Recording]):
    model = TeamimReading
    extra = 0
    raw_id_fields = ["reader"]


class RecordingForm(ModelForm[Recording]):
    """The topics are typed as tags separated by commas, not as JSON."""

    topics_text = CharField(
        required=False,
        label="Topics",
        help_text="Short tags separated by commas, lower-case English "
        "(courage, leadership, the fleece test).",
        widget=TextInput(attrs={"size": 80, "dir": "auto"}),
    )

    class Meta:
        model = Recording
        exclude = ["topics"]
        widgets = {
            "description": Textarea(attrs={"rows": 3, "cols": 80, "dir": "auto"})
        }

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        if self.instance.pk:
            self.fields["topics_text"].initial = ", ".join(self.instance.topics)


class HasDescriptionFilter(admin.SimpleListFilter):
    title = "description"
    parameter_name = "described"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin[Recording]
    ) -> list[tuple[str, str]]:
        return [("yes", "Has a description"), ("no", "Needs a description")]

    def queryset(
        self, request: HttpRequest, queryset: QuerySet[Recording]
    ) -> QuerySet[Recording]:
        if self.value() == "yes":
            return queryset.exclude(description="")
        if self.value() == "no":
            return queryset.filter(description="")
        return queryset


@admin.register(Recording)
class RecordingAdmin(admin.ModelAdmin[Recording]):
    form = RecordingForm
    list_display = [
        "__str__",
        "series",
        "teacher",
        "date",
        "media_status",
        "has_description",
    ]
    list_select_related = [
        "part",
        "part__unit",
        "part__unit__book",
        "series",
        "teacher",
    ]
    list_filter = [
        "media_status",
        "part__unit__book__group__corpus",
        HasDescriptionFilter,
    ]
    readonly_fields = ["media_checked_at", "audio_bytes"]
    actions = ["mark_media_ok", "mark_media_broken"]
    search_fields = [
        "description",
        "part__unit__book__slug",
        "part__unit__slug",
        "part__slug",
        "part__unit__book__group__slug",
    ]
    raw_id_fields = ["part", "teacher"]
    inlines = [TeamimReadingInline]

    @admin.display(boolean=True, description="Described")
    def has_description(self, obj: Recording) -> bool:
        return bool(obj.description)

    def save_model(
        self,
        request: HttpRequest,
        obj: Recording,
        form: ModelForm[Recording],
        change: bool,
    ) -> None:
        if "audio" in form.changed_data:
            # a new upload is not the file the last check looked at
            obj.media_status = MediaStatus.UNCHECKED
            obj.media_checked_at = None
            obj.audio_bytes = None
        if "topics_text" in form.changed_data:
            obj.topics = normalize_topics(form.cleaned_data["topics_text"])
        super().save_model(request, obj, form, change)
        if "audio" in form.changed_data and obj.audio:
            print("creating encoder job for", str(obj))
            create_transcoder_job(obj.audio)

    @admin.action(description="Mark the selected recordings' audio as loading (ok)")
    def mark_media_ok(
        self, request: HttpRequest, queryset: QuerySet[Recording]
    ) -> None:
        queryset.update(media_status=MediaStatus.OK)

    @admin.action(
        description="Hide the selected recordings' players ('being restored')"
    )
    def mark_media_broken(
        self, request: HttpRequest, queryset: QuerySet[Recording]
    ) -> None:
        queryset.update(media_status=MediaStatus.BROKEN)

    def save_formset(
        self,
        request: HttpRequest,
        form: ModelForm[Recording],
        formset: BaseModelFormSet[TeamimReading, ModelForm[TeamimReading]],
        change: bool,
    ) -> None:
        for reading_form in formset.forms:
            if "audio" in reading_form.changed_data:
                reading_form.instance.media_status = MediaStatus.UNCHECKED
                reading_form.instance.media_checked_at = None
        super().save_formset(request, form, formset, change)
        for reading_form in formset.forms:
            if "audio" in reading_form.changed_data and reading_form.instance.audio:
                print("creating encoder job for", str(reading_form.instance))
                create_transcoder_job(reading_form.instance.audio)


class SchedulePauseInline(admin.TabularInline[SchedulePause, Schedule]):
    model = SchedulePause


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin[Schedule]):
    list_display = [
        "name",
        "start_date",
        "track",
        "per_day",
        "owner",
        "active",
        "is_featured",
        "slug",
    ]
    list_filter = ["track", "active", "is_featured", "calendar"]
    raw_id_fields = ["owner"]
    inlines = [SchedulePauseInline]


# A learner's own data: shown read-only, for support. Staff do not edit it.
class _ReadOnly[M: models.Model](admin.ModelAdmin[M]):
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: M | None = None) -> bool:
        return False


@admin.register(RecordingPosition)
class RecordingPositionAdmin(_ReadOnly[RecordingPosition]):
    list_display = ["user", "recording", "position_seconds", "updated_at"]
    raw_id_fields = ["user", "recording"]


@admin.register(UnitCompletion)
class UnitCompletionAdmin(_ReadOnly[UnitCompletion]):
    list_display = ["user", "unit", "completed_at"]
    raw_id_fields = ["user", "unit", "recording"]


@admin.register(LearningDay)
class LearningDayAdmin(_ReadOnly[LearningDay]):
    list_display = ["user", "day", "listened_seconds", "units_learned"]
    raw_id_fields = ["user"]


@admin.register(LearnerSettings)
class LearnerSettingsAdmin(_ReadOnly[LearnerSettings]):
    list_display = [
        "user",
        "timezone",
        "reminder_enabled",
        "reminder_time",
        "whatsapp_enabled",
        "weekly_email_enabled",
        "friday_packet_enabled",
    ]
    exclude = ["unsubscribe_token"]
    raw_id_fields = ["user"]


@admin.register(ScheduleFollow)
class ScheduleFollowAdmin(_ReadOnly[ScheduleFollow]):
    list_display = ["user", "schedule", "active", "created_at"]
    raw_id_fields = ["user", "schedule"]


@admin.register(OutboundMessage)
class OutboundMessageAdmin(_ReadOnly[OutboundMessage]):
    list_display = ["created_at", "user", "channel", "kind", "day", "status"]
    list_filter = ["channel", "kind", "status"]
    raw_id_fields = ["user"]


@admin.register(InboundMessage)
class InboundMessageAdmin(_ReadOnly[InboundMessage]):
    list_display = ["created_at", "channel", "user", "parsed_intent", "handled_at"]
    list_filter = ["channel", "parsed_intent"]
    raw_id_fields = ["user"]


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin[Video]):
    list_display = ["title", "youtube_id", "channel", "published_at", "embeddable"]
    list_filter = ["channel", "embeddable"]
    search_fields = ["title", "youtube_id", "description"]


@admin.register(VideoLink)
class VideoLinkAdmin(admin.ModelAdmin[VideoLink]):
    """Suggested links wait here; the 'Confirm' action is what puts a video on
    the site."""

    list_display = ["video", "kind", "unit", "teacher", "status", "suggested_by"]
    list_filter = ["status", "kind", "suggested_by"]
    raw_id_fields = ["video", "unit", "part", "teacher", "confirmed_by"]
    actions = ["confirm_selected", "reject_selected"]

    @admin.action(description="Confirm the selected links (show them on the site)")
    def confirm_selected(
        self, request: HttpRequest, queryset: models.QuerySet[VideoLink]
    ) -> None:
        count = queryset.exclude(status=VideoLink.Status.CONFIRMED).update(
            status=VideoLink.Status.CONFIRMED,
            confirmed_by=request.user.pk,
            confirmed_at=timezone.now(),
        )
        self.message_user(request, f"Confirmed {count}.")

    @admin.action(description="Reject the selected links")
    def reject_selected(
        self, request: HttpRequest, queryset: models.QuerySet[VideoLink]
    ) -> None:
        count = queryset.update(status=VideoLink.Status.REJECTED)
        self.message_user(request, f"Rejected {count}.")


def _uuid(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(value or "")
    except ValueError:
        return None


def _day_param(value: str | None) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(value or "")
    except ValueError:
        return None


def _next_learning_day(schedule: Schedule) -> datetime.date | None:
    """Today in the schedule's time zone, or the next day with a class (no post
    is expected on Shabbat or yom tov)."""
    day = local_today(schedule.timezone, timezone.now())
    for _ in range(10):
        if schedule_day(schedule, day).kind in (DayKind.LEARN, DayKind.REVIEW):
            return day
        day += datetime.timedelta(days=1)
    return None


def _steps_of(schedule: Schedule, day: datetime.date) -> list[tuple[str, str, int]]:
    """(label, page path, unit id) of the day's perakim."""
    plan = schedule_day(schedule, day)
    lessons = lessons_by_id(
        step.recording_ids[0] for step in plan.steps if step.recording_ids
    )
    found: list[tuple[str, str, int]] = []
    for step in plan.steps:
        lesson = lessons.get(step.recording_ids[0]) if step.recording_ids else None
        if lesson is not None:
            found.append((lesson_label(lesson), lesson_path(lesson), step.unit_id))
    return found


def _post_links(post: DailyPost) -> list[tuple[str, str]]:
    return [
        (label, path_) for label, path_, _unit in _steps_of(post.schedule, post.day)
    ]


def _prefill(steps: list[tuple[str, str, int]], language: str) -> str:
    """The day's perakim, each with its summary (published or draft) to edit."""
    blocks: list[str] = []
    for label, _path, unit_id in steps:
        summary = (
            PerekSummary.objects.filter(unit_id=unit_id, language=language)
            .order_by("source_name", "id")
            .first()
        )
        if summary is not None:
            blocks.append(f"{label}\n{summary.body.strip()}")
    return "\n\n".join(blocks)


# Hebrew and mixed text: the browser picks the direction of each textarea
def _auto_direction() -> Textarea:
    return Textarea(attrs={"dir": "auto", "rows": 12})


class PerekSummaryForm(ModelForm[PerekSummary]):
    class Meta:
        model = PerekSummary
        fields = "__all__"
        widgets = {"body": _auto_direction()}


class DailyPostForm(ModelForm[DailyPost]):
    class Meta:
        model = DailyPost
        fields = "__all__"
        widgets = {"body_en": _auto_direction(), "body_he": _auto_direction()}


class _PublishActions[M: models.Model](admin.ModelAdmin[M]):
    """Publish and unpublish actions for models with `status` and `published_at`."""

    actions = ["publish_selected", "unpublish_selected"]

    @admin.action(
        description="Publish the selected (visible on the site, in the email)"
    )
    def publish_selected(self, request: HttpRequest, queryset: QuerySet[M]) -> None:
        count = queryset.exclude(status=Status.PUBLISHED).update(
            status=Status.PUBLISHED, published_at=timezone.now()
        )
        self.message_user(request, f"Published {count}.")

    @admin.action(description="Back to draft (hidden from the site)")
    def unpublish_selected(self, request: HttpRequest, queryset: QuerySet[M]) -> None:
        count = queryset.update(status=Status.DRAFT, published_at=None)
        self.message_user(request, f"Moved {count} back to draft.")


@admin.register(PerekSummary)
class PerekSummaryAdmin(_PublishActions[PerekSummary]):
    list_display = ["unit", "language", "source_name", "status", "published_at"]
    list_filter = ["status", "language", "source_name"]
    raw_id_fields = ["unit", "created_by"]
    form = PerekSummaryForm

    def save_model(
        self,
        request: HttpRequest,
        obj: PerekSummary,
        form: ModelForm[PerekSummary],
        change: bool,
    ) -> None:
        if obj.status == Status.PUBLISHED and obj.published_at is None:
            obj.published_at = timezone.now()
        if obj.created_by is None:
            obj.created_by = request.user  # type: ignore[assignment]
        super().save_model(request, obj, form, change)


@admin.register(DailyPost)
class DailyPostAdmin(_PublishActions[DailyPost]):
    """The daily post, written once: draft, preview, publish, copy for WhatsApp.

    /admin/tssite/dailypost/add/?schedule=<id>&day=YYYY-MM-DD starts a post with
    the day's perakim and their summaries (without `day`, the schedule's next
    learning day)."""

    list_display = ["day", "schedule", "title", "status", "published_at"]
    list_filter = ["status", "schedule"]
    raw_id_fields = ["created_by"]
    form = DailyPostForm
    readonly_fields = ["whatsapp_copy", "email_day"]

    fields = [
        "schedule",
        "day",
        "title",
        "body_en",
        "body_he",
        "status",
        "published_at",
        "created_by",
        "email_day",
        "whatsapp_copy",
    ]

    @admin.display(description="Copy for WhatsApp")
    def whatsapp_copy(self, obj: DailyPost) -> str:
        if not obj.pk:
            return "Save the post first, then copy it for WhatsApp here."
        url = reverse("admin:tssite_dailypost_whatsapp", args=[obj.pk])
        return format_html(
            '<a class="button" href="{}" target="_blank">Open the WhatsApp text (select all, copy)</a>',
            url,
        )

    @admin.display(description="Which day the email uses")
    def email_day(self, obj: DailyPost) -> str:
        schedule = Schedule.objects.filter(pk=obj.schedule_id).first()
        if schedule is None:
            return "Choose a schedule and a day."
        zone = schedule.timezone
        now = timezone.now()
        shown = [
            f"{name}: {now.astimezone(zoneinfo.ZoneInfo(tz)):%a %b %d}"
            for name, tz in (
                ("New York", "America/New_York"),
                ("Jerusalem", "Asia/Jerusalem"),
            )
        ]
        return (
            f"The day is a date in the schedule's time zone ({zone}); the reminder "
            f"email sends this post when that date is today for the learner. "
            f"Right now it is {' · '.join(shown)}. Published posts only."
        )

    def get_urls(self) -> list[URLPattern]:
        custom = [
            path(
                "<int:pk>/whatsapp/",
                self.admin_site.admin_view(self.whatsapp_view),
                name="tssite_dailypost_whatsapp",
            )
        ]
        return custom + super().get_urls()

    def whatsapp_view(self, request: HttpRequest, pk: int) -> HttpResponse:
        """The post as WhatsApp text (staff only), for copying."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        post = get_object_or_404(DailyPost, pk=pk)
        links = [
            (label, f"{settings.REMINDER_SITE_URL}{path_}")
            for label, path_ in _post_links(post)
        ]
        text = whatsapp_text(post.title, post.body_en, post.body_he, links)
        return HttpResponse(text, content_type="text/plain; charset=utf-8")

    def get_changeform_initial_data(
        self, request: HttpRequest
    ) -> dict[str, str | list[str]]:
        initial = dict(super().get_changeform_initial_data(request))
        wanted = _uuid(request.GET.get("schedule"))
        schedule = Schedule.objects.filter(pk=wanted).first() if wanted else None
        if schedule is None:
            return initial
        day = _day_param(request.GET.get("day")) or _next_learning_day(schedule)
        if day is None:
            return initial
        steps = _steps_of(schedule, day)
        initial.update(
            {
                "schedule": str(schedule.pk),
                "day": day.isoformat(),
                "title": ", ".join(label for label, _path, _unit in steps),
                "body_en": _prefill(steps, Language.ENGLISH),
                "body_he": _prefill(steps, Language.HEBREW),
            }
        )
        return initial

    def save_model(
        self,
        request: HttpRequest,
        obj: DailyPost,
        form: ModelForm[DailyPost],
        change: bool,
    ) -> None:
        if obj.status == Status.PUBLISHED and obj.published_at is None:
            obj.published_at = timezone.now()
        if obj.created_by is None:
            obj.created_by = request.user  # type: ignore[assignment]
        super().save_model(request, obj, form, change)


@admin.register(Teacher)
class TeacherAdmin(admin.ModelAdmin[Teacher]):
    """Teachers and readers. `tradition` is what lists sort on (Sephardic first);
    the links feed the teacher's own page."""

    list_display = ["__str__", "slug", "tradition", "is_active"]
    list_filter = ["tradition", "is_active"]
    search_fields = ["fname", "lname", "slug"]
    fieldsets = [
        (None, {"fields": ["title", "fname", "mname", "lname", "slug", "is_active"]}),
        ("Lists", {"fields": ["tradition"]}),
        ("Bio", {"fields": ["short_bio", "long_bio", "image_url", "image"]}),
        (
            "Their own output",
            {"fields": ["website_url", "podcast_url", "youtube_url", "articles_url"]},
        ),
    ]


class BookIntroForm(ModelForm[BookIntro]):
    class Meta:
        model = BookIntro
        fields = "__all__"
        widgets = {
            "summary": _auto_direction(),
            "body": _auto_direction(),
            "timeline": _auto_direction(),
            "key_people": _auto_direction(),
        }


@admin.register(BookIntro)
class BookIntroAdmin(_PublishActions[BookIntro]):
    list_display = ["book", "language", "status", "published_at"]
    list_filter = ["status", "language", "book__group__corpus"]
    raw_id_fields = ["book"]
    form = BookIntroForm


@admin.register(ExternalResource)
class ExternalResourceAdmin(admin.ModelAdmin[ExternalResource]):
    list_display = ["name", "key", "kind", "permission", "site"]
    list_filter = ["kind", "permission"]
    search_fields = ["name", "key"]
    prepopulated_fields = {"key": ["name"]}


class NeedsSynopsis(admin.SimpleListFilter):
    """Links with no synopsis yet: they stay hidden until someone writes one."""

    title = "synopsis"
    parameter_name = "synopsis"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin[ExternalLink]
    ) -> list[tuple[str, str]]:
        return [("missing", "Needs a synopsis"), ("written", "Has a synopsis")]

    def queryset(
        self, request: HttpRequest, queryset: QuerySet[ExternalLink]
    ) -> QuerySet[ExternalLink]:
        if self.value() == "missing":
            return queryset.filter(synopsis="")
        if self.value() == "written":
            return queryset.exclude(synopsis="")
        return queryset


@admin.register(ExternalLink)
class ExternalLinkAdmin(admin.ModelAdmin[ExternalLink]):
    actions = ["publish_selected", "unpublish_selected"]
    list_display = [
        "__str__",
        "resource",
        "unit",
        "status",
        "has_synopsis",
        "checked_at",
    ]
    list_filter = ["status", "resource", NeedsSynopsis]
    list_select_related = ["resource", "unit"]
    raw_id_fields = ["book", "unit"]
    search_fields = ["title", "url", "synopsis"]

    @admin.action(description="Publish the selected (needs a synopsis)")
    def publish_selected(
        self, request: HttpRequest, queryset: QuerySet[ExternalLink]
    ) -> None:
        count = queryset.exclude(synopsis="").update(status=Status.PUBLISHED)
        skipped = queryset.filter(synopsis="").count()
        self.message_user(
            request,
            f"Published {count}."
            + (f" {skipped} have no synopsis yet and stay draft." if skipped else ""),
        )

    @admin.action(description="Back to draft (hidden from the site)")
    def unpublish_selected(
        self, request: HttpRequest, queryset: QuerySet[ExternalLink]
    ) -> None:
        count = queryset.update(status=Status.DRAFT)
        self.message_user(request, f"Moved {count} back to draft.")

    @admin.display(boolean=True, description="Synopsis")
    def has_synopsis(self, obj: ExternalLink) -> bool:
        return bool(obj.synopsis)


admin.site.register(SchedulePause)


class _ReviewActions[M: models.Model](admin.ModelAdmin[M]):
    """Draft, review and publish for Track D's study content (C-15): publishing
    is the review, so it stamps who reviewed it and when. AI drafts (D-18) say
    so in the list and can be filtered."""

    actions = ["review_and_publish", "back_to_draft"]
    readonly_fields = ["reviewed_by", "reviewed_at", "ai_drafted", "created_at"]

    @admin.action(description="I reviewed these: publish them")
    def review_and_publish(self, request: HttpRequest, queryset: QuerySet[M]) -> None:
        now = timezone.now()
        count = queryset.exclude(status=Status.PUBLISHED).update(
            status=Status.PUBLISHED,
            published_at=now,
            reviewed_by=request.user,
            reviewed_at=now,
        )
        self.message_user(request, f"Reviewed and published {count}.")

    @admin.action(description="Back to draft (hidden everywhere)")
    def back_to_draft(self, request: HttpRequest, queryset: QuerySet[M]) -> None:
        count = queryset.update(status=Status.DRAFT, published_at=None)
        self.message_user(request, f"Moved {count} back to draft.")

    def save_model(
        self, request: HttpRequest, obj: M, form: ModelForm[M], change: bool
    ) -> None:
        now = timezone.now()
        if getattr(obj, "created_by_id", None) is None:
            obj.created_by = request.user  # type: ignore[attr-defined]  # every reviewed model has it
        if getattr(obj, "status", "") == Status.PUBLISHED:
            if getattr(obj, "published_at", None) is None:
                obj.published_at = now  # type: ignore[attr-defined]  # every reviewed model has it
            obj.reviewed_by = request.user  # type: ignore[attr-defined]  # every reviewed model has it
            obj.reviewed_at = now  # type: ignore[attr-defined]  # every reviewed model has it
        super().save_model(request, obj, form, change)


class DiscussionPromptForm(ModelForm[DiscussionPrompt]):
    class Meta:
        model = DiscussionPrompt
        fields = "__all__"
        widgets = {
            "text_en": _auto_direction(),
            "text_he": _auto_direction(),
            "answer_en": _auto_direction(),
            "answer_he": _auto_direction(),
        }


@admin.register(DiscussionPrompt)
class DiscussionPromptAdmin(_ReviewActions[DiscussionPrompt]):
    list_display = [
        "__str__",
        "kind",
        "audience",
        "status",
        "ai_drafted",
        "reviewed_by",
    ]
    list_filter = ["status", "kind", "audience", "ai_drafted"]
    search_fields = ["text_en", "text_he", "parasha_slug"]
    raw_id_fields = ["unit", "created_by"]
    form = DiscussionPromptForm


@admin.register(Recap)
class RecapAdmin(_ReviewActions[Recap]):
    """Three lines per perek, a JSON list: ["Midian oppresses Israel.", ...]."""

    list_display = ["__str__", "language", "status", "ai_drafted", "reviewed_by"]
    list_filter = ["status", "language", "ai_drafted"]
    raw_id_fields = ["unit", "created_by"]


class FlashcardForm(ModelForm[Flashcard]):
    class Meta:
        model = Flashcard
        fields = "__all__"
        widgets = {"front": _auto_direction(), "back": _auto_direction()}


@admin.register(Flashcard)
class FlashcardAdmin(_ReviewActions[Flashcard]):
    list_display = ["__str__", "language", "status", "ai_drafted", "reviewed_by"]
    list_filter = ["status", "language", "ai_drafted"]
    search_fields = ["front", "back"]
    raw_id_fields = ["unit", "recording", "created_by"]
    form = FlashcardForm


class QuizQuestionForm(ModelForm[QuizQuestion]):
    class Meta:
        model = QuizQuestion
        fields = "__all__"
        widgets = {
            "prompt": _auto_direction(),
            "explanation": _auto_direction(),
            "ashkenazi_note": _auto_direction(),
        }


class QuizQuestionInline(admin.StackedInline[QuizQuestion, Quiz]):
    """`choices` is a JSON list of strings; `answer` is [index of the right
    choice], or [] for put-in-order (choices listed in the right order)."""

    model = QuizQuestion
    form = QuizQuestionForm
    extra = 0
    raw_id_fields = ["recording"]


@admin.register(Quiz)
class QuizAdmin(_ReviewActions[Quiz]):
    list_display = ["__str__", "scope", "status", "ai_drafted", "reviewed_by"]
    list_filter = ["status", "scope", "ai_drafted"]
    search_fields = ["title", "title_he", "parasha_slug"]
    raw_id_fields = ["unit", "book", "created_by"]
    inlines = [QuizQuestionInline]
