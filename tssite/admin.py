import logging

from django import forms
from django.contrib import admin, messages
from django.db.models import Count, Q, QuerySet
from django.forms import BaseModelFormSet, ModelForm, ValidationError
from django.http import HttpRequest

from tssite.library.api import summaries
from tssite.media.api import create_transcoder_job
from tssite.models import (
    Book,
    BookGroup,
    Corpus,
    Part,
    PerekSummary,
    Recording,
    Schedule,
    SchedulePause,
    Series,
    Sponsor,
    Teacher,
    TeamimReading,
    Unit,
)
from tssite.schedules.api import DAY_TYPE_KEYS, DAY_TYPES, GROUPS

logger = logging.getLogger(__name__)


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


@admin.register(PerekSummary)
class PerekSummaryAdmin(admin.ModelAdmin[PerekSummary]):
    """The daily summaries from the WhatsApp group: entered or imported as drafts
    (`manage.py import_summaries`), shown on the perek page once published."""

    list_display = ["unit", "language", "posted_on", "status", "updated_at"]
    list_filter = ["status", "language", "unit__book__group__corpus"]
    list_select_related = ["unit", "unit__book"]
    search_fields = ["unit__book__slug", "unit__slug", "body"]
    date_hierarchy = "posted_on"
    raw_id_fields = ["unit"]
    readonly_fields = ["status", "published_at", "updated_at"]
    fields = [
        "unit",
        "language",
        "posted_on",
        "body",
        "source_url",
        "status",
        "published_at",
        "updated_at",
    ]
    actions = ["publish", "unpublish"]

    @admin.action(description="Publish the selected summaries")
    def publish(self, request: HttpRequest, queryset: QuerySet[PerekSummary]) -> None:
        count = summaries.publish(queryset)
        self.message_user(request, f"Published {count} summaries.", messages.SUCCESS)

    @admin.action(description="Move the selected summaries back to draft")
    def unpublish(self, request: HttpRequest, queryset: QuerySet[PerekSummary]) -> None:
        count = summaries.unpublish(queryset)
        self.message_user(
            request, f"Moved {count} summaries to draft.", messages.SUCCESS
        )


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
    def clean(self) -> dict[str, object]:
        cleaned = super().clean() or {}
        # The audio's S3 path is built from the teacher, so an upload without one
        # would fail after the form was accepted. Only a new upload needs one:
        # deleting a teacher leaves saved audio with no teacher, still editable.
        if (
            "audio" in self.changed_data
            and cleaned.get("audio")
            and not cleaned.get("teacher")
        ):
            raise ValidationError("Choose the teacher before uploading audio.")
        return cleaned


class HasAudioFilter(admin.SimpleListFilter):
    title = "audio"
    parameter_name = "audio"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin[Recording]
    ) -> list[tuple[str, str]]:
        return [("yes", "Has audio"), ("no", "No audio")]

    def queryset(
        self, request: HttpRequest, queryset: QuerySet[Recording]
    ) -> QuerySet[Recording]:
        no_audio = Q(audio__isnull=True) | Q(audio="")
        no_url = Q(audio_url__isnull=True) | Q(audio_url="")
        if self.value() == "yes":
            return queryset.exclude(no_audio & no_url)
        if self.value() == "no":
            return queryset.filter(no_audio & no_url)
        return queryset


def _transcode(request: HttpRequest, label: str, audio: object) -> None:
    """Ask the transcoder to re-encode an upload; never lose the upload if it fails."""
    try:
        create_transcoder_job(audio)  # type: ignore[arg-type]  # FieldFile
    except Exception:
        # The error can carry AWS identifiers: log it, don't show it to staff.
        logger.exception("transcoder job for %s failed", label)
        messages.warning(
            request,
            f"Saved {label}, but re-encoding could not be started. "
            "The audio is uploaded and can be played as is.",
        )


@admin.register(Recording)
class RecordingAdmin(admin.ModelAdmin[Recording]):
    form = RecordingForm
    list_display = ["__str__", "series", "teacher", "date", "has_audio"]
    list_select_related = [
        "part",
        "part__unit",
        "part__unit__book",
        "series",
        "teacher",
    ]
    list_filter = [
        HasAudioFilter,
        "part__unit__book__group__corpus",
        "series",
        "teacher",
    ]
    date_hierarchy = "date"
    search_fields = [
        "part__unit__book__slug",
        "part__unit__slug",
        "part__slug",
        "part__unit__book__group__slug",
        "teacher__fname",
        "teacher__lname",
    ]
    raw_id_fields = ["part"]
    autocomplete_fields = ["teacher"]
    inlines = [TeamimReadingInline]

    @admin.display(boolean=True, description="Audio")
    def has_audio(self, obj: Recording) -> bool:
        return bool(obj.audio or obj.audio_url)

    def save_model(
        self,
        request: HttpRequest,
        obj: Recording,
        form: ModelForm[Recording],
        change: bool,
    ) -> None:
        super().save_model(request, obj, form, change)
        if "audio" in form.changed_data and obj.audio:
            _transcode(request, str(obj), obj.audio)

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
                _transcode(
                    request, str(reading_form.instance), reading_form.instance.audio
                )


@admin.register(Teacher)
class TeacherAdmin(admin.ModelAdmin[Teacher]):
    list_display = ["__str__", "short_bio", "recording_count"]
    search_fields = ["fname", "lname", "mname"]
    # The recording form's teacher autocomplete pages through this queryset.
    ordering = ["lname", "fname", "pk"]

    def get_queryset(self, request: HttpRequest) -> QuerySet[Teacher]:
        return super().get_queryset(request).annotate(_recordings=Count("recordings"))

    @admin.display(ordering="_recordings", description="Recordings")
    def recording_count(self, obj: Teacher) -> int:
        return int(getattr(obj, "_recordings", 0))


class SchedulePauseInline(admin.TabularInline[SchedulePause, Schedule]):
    model = SchedulePause


class ScheduleForm(forms.ModelForm[Schedule]):
    """The days a schedule skips as one tick box per type of day, and shortcuts that
    tick a whole group of them."""

    skip_days = forms.MultipleChoiceField(
        label="Days with no class",
        choices=list(DAY_TYPES),
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )
    also_skip = forms.MultipleChoiceField(
        label="Also skip all of",
        choices=[
            (
                "yom_tov",
                "Yom tov (Rosh HaShanah, Yom Kippur, Sukkot, Shemini Atzeret, "
                "Simhat Torah, Pesah, Shavuot)",
            ),
            ("hol_hamoed", "Hol HaMoed (Sukkot and Pesah)"),
        ],
        widget=forms.CheckboxSelectMultiple,
        required=False,
        help_text="A shortcut: it ticks every day in the group when you save.",
    )

    class Meta:
        model = Schedule
        fields = (
            "name",
            "official",
            "description",
            "start_date",
            "pace",
            "calendar",
            "skip_days",
        )

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]  # Django's own signature
        self.initial["skip_days"] = self.instance.skip_day_types

    def clean(self) -> dict[str, object]:
        cleaned = super().clean() or {}
        chosen = set(cleaned.get("skip_days") or [])
        for group in cleaned.get("also_skip") or []:
            chosen.update(GROUPS[group])
        # one string, in the order of the year
        cleaned["skip_days"] = ",".join(
            kind for kind in DAY_TYPE_KEYS if kind in chosen
        )
        return cleaned


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin[Schedule]):
    form = ScheduleForm
    inlines = [SchedulePauseInline]
    list_display = (
        "name",
        "official",
        "start_date",
        "pace",
        "calendar",
        "pause_count",
    )
    list_filter = ["official"]
    search_fields = ["name"]

    def get_queryset(self, request: HttpRequest) -> QuerySet[Schedule]:
        return super().get_queryset(request).annotate(_pauses=Count("schedulepause"))

    @admin.display(ordering="_pauses", description="Pauses")
    def pause_count(self, obj: Schedule) -> int:
        return int(getattr(obj, "_pauses", 0))


admin.site.register(SchedulePause)
