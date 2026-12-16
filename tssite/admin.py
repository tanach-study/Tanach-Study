from django import forms
from django.contrib import admin
from django.forms import BaseModelFormSet, ModelForm
from django.http import HttpRequest

from tssite.media.api import create_transcoder_job
from tssite.models import (
    Book,
    BookGroup,
    Corpus,
    Part,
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
                "Yom tov (Rosh Hashanah, Yom Kippur, Sukkot, Shemini Atzeret, "
                "Simchat Torah, Pesach, Shavuot)",
            ),
            ("chol_hamoed", "Chol HaMoed (Sukkot and Pesach)"),
        ],
        widget=forms.CheckboxSelectMultiple,
        required=False,
        help_text="A shortcut: it ticks every day in the group when you save.",
    )

    class Meta:
        model = Schedule
        fields = ("name", "start_date", "pace", "calendar", "skip_days")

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
    list_display = ("name", "start_date", "pace", "calendar")


admin.site.register(Teacher)
admin.site.register(SchedulePause)
