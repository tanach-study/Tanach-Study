from django.contrib import admin
from django.db import models
from django.forms import BaseModelFormSet, ModelForm, Textarea
from django.http import HttpRequest

from tssite.media.api import create_transcoder_job
from tssite.models import (
    Book,
    BookGroup,
    Corpus,
    DailyPost,
    LearnerSettings,
    LearningDay,
    Part,
    PerekSummary,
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
)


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


@admin.register(Recording)
class RecordingAdmin(admin.ModelAdmin[Recording]):
    list_display = ["__str__", "series", "teacher", "date"]
    list_select_related = [
        "part",
        "part__unit",
        "part__unit__book",
        "series",
        "teacher",
    ]
    list_filter = ["part__unit__book__group__corpus"]
    search_fields = [
        "part__unit__book__slug",
        "part__unit__slug",
        "part__slug",
        "part__unit__book__group__slug",
    ]
    raw_id_fields = ["part", "teacher"]
    inlines = [TeamimReadingInline]

    def save_model(
        self,
        request: HttpRequest,
        obj: Recording,
        form: ModelForm[Recording],
        change: bool,
    ) -> None:
        super().save_model(request, obj, form, change)
        if "audio" in form.changed_data and obj.audio:
            print("creating encoder job for", str(obj))
            create_transcoder_job(obj.audio)

    def save_formset(
        self,
        request: HttpRequest,
        form: ModelForm[Recording],
        formset: BaseModelFormSet[TeamimReading, ModelForm[TeamimReading]],
        change: bool,
    ) -> None:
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
    list_display = ["user", "timezone", "reminder_enabled", "reminder_time"]
    exclude = ["unsubscribe_token"]
    raw_id_fields = ["user"]


@admin.register(ScheduleFollow)
class ScheduleFollowAdmin(_ReadOnly[ScheduleFollow]):
    list_display = ["user", "schedule", "active", "created_at"]
    raw_id_fields = ["user", "schedule"]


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


@admin.register(PerekSummary)
class PerekSummaryAdmin(admin.ModelAdmin[PerekSummary]):
    list_display = ["unit", "language", "source_name", "status", "published_at"]
    list_filter = ["status", "language", "source_name"]
    raw_id_fields = ["unit", "created_by"]
    form = PerekSummaryForm


@admin.register(DailyPost)
class DailyPostAdmin(admin.ModelAdmin[DailyPost]):
    list_display = ["day", "schedule", "title", "status", "published_at"]
    list_filter = ["status", "schedule"]
    raw_id_fields = ["created_by"]
    form = DailyPostForm


admin.site.register(Teacher)
admin.site.register(SchedulePause)
