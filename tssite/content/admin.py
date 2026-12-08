"""Admin for dedications (spec 59): the approval queue for sponsorships.

A sponsorship shows on a page only once it is approved here, and staff mark the
payment confirmed by hand (the site takes no payment itself; decision D-28).
Personal dedications are listed read-only for support questions.
"""

from django import forms
from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone

from tssite.content.models import (
    Dedication,
    Insight,
    LearningShare,
    PasukReference,
    ReaderItem,
    ReaderSource,
    ReaderWeek,
    Status,
    StructureOverlay,
)
from tssite.content.reader import week_ready
from tssite.content.structures import parse_units


class LearningShareInline(admin.TabularInline[LearningShare, Dedication]):
    model = LearningShare
    extra = 0
    fields = ("unit", "taken_by_name", "taken_at")
    readonly_fields = ("unit", "taken_by_name", "taken_at")
    can_delete = False


@admin.register(Dedication)
class DedicationAdmin(admin.ModelAdmin[Dedication]):
    list_display = (
        "__str__",
        "scope",
        "day",
        "book",
        "unit",
        "status",
        "payment",
        "payment_ref",
        "personal",
        "created_at",
    )
    list_filter = ("status", "personal", "scope", "kind", "payment")
    search_fields = ("honoree_name", "honoree_hebrew_name", "text", "payment_ref")
    raw_id_fields = ("book", "unit", "schedule")
    readonly_fields = ("public_id", "created_by", "created_at", "approved_at")
    inlines = (LearningShareInline,)
    actions = ("approve", "decline", "mark_paid")

    @admin.action(description="Approve the text (it shows on its pages)")
    def approve(self, request: HttpRequest, queryset: QuerySet[Dedication]) -> None:
        count = queryset.update(
            status=Dedication.Approval.APPROVED, approved_at=timezone.now()
        )
        self.message_user(request, f"{count} approved.", messages.SUCCESS)

    @admin.action(description="Decline (never shows)")
    def decline(self, request: HttpRequest, queryset: QuerySet[Dedication]) -> None:
        count = queryset.update(status=Dedication.Approval.DECLINED, approved_at=None)
        self.message_user(request, f"{count} declined.", messages.SUCCESS)

    @admin.action(description="Mark the payment received")
    def mark_paid(self, request: HttpRequest, queryset: QuerySet[Dedication]) -> None:
        count = queryset.update(payment=Dedication.Payment.PAID)
        self.message_user(request, f"{count} marked paid.", messages.SUCCESS)


@admin.register(Insight)
class InsightAdmin(admin.ModelAdmin[Insight]):
    """Insights and the anthology (spec 65). To make one from a class moment,
    open /admin/tssite/insight/add/?recording=<id>&at_seconds=<s>&unit=<id>: the
    form starts filled in. Outside teachers show only as far as `permission`
    allows (D-10, D-30)."""

    list_display = (
        "__str__",
        "kind",
        "verse_start",
        "teacher",
        "outside_teacher_name",
        "permission",
        "status",
    )
    list_filter = ("status", "kind", "permission", "language")
    search_fields = ("body", "outside_teacher_name", "source_name")
    raw_id_fields = ("unit", "recording", "teacher")
    readonly_fields = ("created_by", "updated_at")
    actions = ("publish", "unpublish")

    def save_model(
        self, request: HttpRequest, obj: Insight, form: object, change: bool
    ) -> None:
        if not change and obj.created_by_id is None and request.user.is_authenticated:
            obj.created_by_id = request.user.pk
        super().save_model(request, obj, form, change)

    @admin.action(description="Publish")
    def publish(self, request: HttpRequest, queryset: QuerySet[Insight]) -> None:
        count = queryset.update(status=Status.PUBLISHED)
        self.message_user(request, f"{count} published.", messages.SUCCESS)

    @admin.action(description="Back to draft")
    def unpublish(self, request: HttpRequest, queryset: QuerySet[Insight]) -> None:
        count = queryset.update(status=Status.DRAFT)
        self.message_user(request, f"{count} back to draft.", messages.SUCCESS)


class StructureOverlayForm(forms.ModelForm[StructureOverlay]):
    class Meta:
        model = StructureOverlay
        fields = "__all__"

    def clean_units(self) -> object:
        units = self.cleaned_data["units"]
        try:
            parse_units(units)
        except ValueError as error:
            raise forms.ValidationError(str(error)) from error
        return units


@admin.register(StructureOverlay)
class StructureOverlayAdmin(admin.ModelAdmin[StructureOverlay]):
    """Structures of a perek (spec 67), entered by hand (C-15). `units` example:
    [{"start_verse": 1, "end_verse": 6, "label": "Oppression"},
     {"start_verse": 7, "end_verse": 10, "label": "The prophet"},
     {"start_verse": 11, "end_verse": 24, "label": "The call", "pair_with": 0}]"""

    form = StructureOverlayForm
    list_display = ("__str__", "status", "sort")
    list_filter = ("status", "source_name")
    raw_id_fields = ("unit",)


@admin.register(ReaderSource)
class ReaderSourceAdmin(admin.ModelAdmin[ReaderSource]):
    """Shabbat reader writers (spec 68, J36a). `permission` decides what of a
    piece goes in the email (J35b); record any full-text permission in the note."""

    list_display = ("name", "tradition", "language", "permission", "status", "sort")
    list_filter = ("status", "tradition", "permission", "language")
    prepopulated_fields = {"key": ("name",)}


class ReaderItemInline(admin.StackedInline[ReaderItem, ReaderWeek]):
    model = ReaderItem
    extra = 0
    fields = (
        "source",
        "title",
        "url",
        "language",
        "topics",
        "excerpt",
        "synopsis",
        "pdf_url",
    )


@admin.register(ReaderWeek)
class ReaderWeekAdmin(admin.ModelAdmin[ReaderWeek]):
    """One Shabbat's reader. Write or check every synopsis, then approve the
    week; nothing is sent before that (spec 68)."""

    list_display = ("shabbat", "approved_at", "approved_by")
    readonly_fields = ("approved_at", "approved_by")
    inlines = (ReaderItemInline,)
    actions = ("approve", "unapprove")

    @admin.action(description="Approve this week (every synopsis checked)")
    def approve(self, request: HttpRequest, queryset: QuerySet[ReaderWeek]) -> None:
        for week in queryset:
            problems = week_ready(week)
            if problems:
                self.message_user(
                    request,
                    f"{week}: not approved. " + "; ".join(problems),
                    level=messages.WARNING,
                )
                continue
            if not week.items.exists():
                self.message_user(
                    request, f"{week}: no pieces, nothing to approve.", messages.WARNING
                )
                continue
            week.approved_at = timezone.now()
            week.approved_by = request.user if request.user.is_authenticated else None
            week.save(update_fields=["approved_at", "approved_by"])
            self.message_user(request, f"{week}: approved.")

    @admin.action(description="Take back the approval")
    def unapprove(self, request: HttpRequest, queryset: QuerySet[ReaderWeek]) -> None:
        queryset.update(approved_at=None, approved_by=None)


@admin.register(PasukReference)
class PasukReferenceAdmin(admin.ModelAdmin[PasukReference]):
    """'This pasuk is discussed in …' (spec 80, J27d), link only."""

    list_display = ("__str__", "collection", "status")
    list_filter = ("status", "collection")
    raw_id_fields = ("unit",)
    actions = ("publish", "unpublish")

    @admin.action(description="Publish")
    def publish(self, request: HttpRequest, queryset: QuerySet[PasukReference]) -> None:
        queryset.update(status=Status.PUBLISHED)

    @admin.action(description="Unpublish")
    def unpublish(
        self, request: HttpRequest, queryset: QuerySet[PasukReference]
    ) -> None:
        queryset.update(status=Status.DRAFT)
