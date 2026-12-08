"""Admin for dubbing (spec 79): record teachers' signed consent, and review,
publish or withdraw dubs. Learners hear only published dubs."""

from django.contrib import admin, messages
from django.contrib.auth.models import User
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.safestring import SafeString

from tssite.media.dubbing import Dub, TeacherDubConsent
from tssite.media.dubbing_service import (
    DubError,
    mark_dub_reviewed,
    publish_dub,
    withdraw_dub,
)


@admin.register(TeacherDubConsent)
class TeacherDubConsentAdmin(admin.ModelAdmin[TeacherDubConsent]):
    list_display = ["teacher", "language", "signed_on", "revoked_on", "note"]
    list_filter = ["language"]
    raw_id_fields = ["teacher"]


def _each(request: HttpRequest, queryset: QuerySet[Dub], act: str) -> None:
    done = 0
    for dub in queryset.select_related("source__teacher"):
        try:
            if act == "review":
                user = request.user
                name = (
                    user.get_full_name() or user.get_username()
                    if isinstance(user, User)
                    else ""
                )
                mark_dub_reviewed(dub, name)
            elif act == "publish":
                publish_dub(dub)
            else:
                withdraw_dub(dub)
            done += 1
        except DubError as error:
            messages.warning(request, f"{dub}: {error}")
    if done:
        messages.success(request, f"{done} dub(s) updated.")


@admin.register(Dub)
class DubAdmin(admin.ModelAdmin[Dub]):
    list_display = ["source", "language", "status", "reviewed_by", "created_at"]
    list_filter = ["language", "status"]
    raw_id_fields = ["source"]
    readonly_fields = [
        "provider",
        "status",
        "reviewed_by",
        "reviewed_at",
        "created_at",
        "player",
    ]
    fields = ["source", "language", "player", "transcript", *readonly_fields[:5]]
    actions = ["review", "publish", "withdraw"]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False  # made by `manage.py dub_recording`

    @admin.display(description="Listen")
    def player(self, obj: Dub) -> SafeString:
        if not obj.audio:
            return format_html("{}", "-")
        return format_html(
            '<audio controls preload="none" src="{}"></audio>', obj.audio.url
        )

    @admin.action(description="Mark reviewed (Torah terms checked) by me")
    def review(self, request: HttpRequest, queryset: QuerySet[Dub]) -> None:
        _each(request, queryset, "review")

    @admin.action(description="Publish (learners can choose it)")
    def publish(self, request: HttpRequest, queryset: QuerySet[Dub]) -> None:
        _each(request, queryset, "publish")

    @admin.action(description="Withdraw")
    def withdraw(self, request: HttpRequest, queryset: QuerySet[Dub]) -> None:
        _each(request, queryset, "withdraw")
