from django.contrib import admin
from django.forms import ModelForm
from django.http import HttpRequest

# Register your models here.
from tssite.media.api import create_transcoder_job
from tssite.models import (
    Class,
    Schedule,
    SchedulePause,
    TalmudSponsor,
    TalmudStudy,
    Teacher,
    Teamim,
)


class ClassAdmin(admin.ModelAdmin[Class]):
    search_fields = ["division", "segment", "section", "unit", "part", "series"]
    list_display = [
        "__str__",
        "division",
        "segment",
        "section",
        "unit",
        "part",
        "series",
        "date",
    ]

    def save_model(
        self, request: HttpRequest, obj: Class, form: ModelForm[Class], change: bool
    ) -> None:
        super().save_model(request, obj, form, change)

        update_fields = []
        if change:
            for key in form.initial:
                if form.initial[key] != form.cleaned_data[key]:
                    update_fields.append(key)
            if "audio" in update_fields:
                print("creating encoder job for", str(obj))
                create_transcoder_job(obj.audio)


class TalmudStudyAdmin(admin.ModelAdmin[TalmudStudy]):
    search_fields = ["seder", "masechet"]

    def save_model(
        self,
        request: HttpRequest,
        obj: TalmudStudy,
        form: ModelForm[TalmudStudy],
        change: bool,
    ) -> None:
        super().save_model(request, obj, form, change)

        update_fields = []
        if change:
            for key in form.initial:
                if form.initial[key] != form.cleaned_data[key]:
                    update_fields.append(key)
            if "audio" in update_fields:
                print("creating encoder job for", str(obj))
                create_transcoder_job(obj.audio)


class TeamimAdmin(admin.ModelAdmin[Teamim]):
    search_fields = ["post", "reader"]
    raw_id_fields = (
        "post",
        "reader",
    )
    list_display = (
        "post",
        "reader",
    )

    def save_model(
        self,
        request: HttpRequest,
        obj: Teamim,
        form: ModelForm[Teamim],
        change: bool,
    ) -> None:
        super().save_model(request, obj, form, change)
        if "audio" in form.changed_data and obj.audio:
            if change:
                print("creating encoder job for existing object", str(obj))
            else:
                print("creating encoder job for new object", str(obj))
            create_transcoder_job(obj.audio)


class SchedulePauseInline(admin.TabularInline[SchedulePause, Schedule]):
    model = SchedulePause


class ScheduleAdmin(admin.ModelAdmin[Schedule]):
    inlines = [
        SchedulePauseInline,
    ]


admin.site.register(Teacher)
admin.site.register(Teamim, TeamimAdmin)
admin.site.register(Class, ClassAdmin)
admin.site.register(TalmudSponsor)
admin.site.register(TalmudStudy, TalmudStudyAdmin)
admin.site.register(Schedule, ScheduleAdmin)
admin.site.register(SchedulePause)
