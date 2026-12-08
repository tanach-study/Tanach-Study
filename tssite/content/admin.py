"""Admin for dedications (spec 59): the approval queue for sponsorships.

A sponsorship shows on a page only once it is approved here, and staff mark the
payment confirmed by hand (the site takes no payment itself; decision D-28).
Personal dedications are listed read-only for support questions.
"""

from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone

from tssite.content.models import Dedication, LearningShare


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
