"""Read-only admin for Release 11's learner data (spec 69): for support only."""

from django.contrib import admin
from django.db import models
from django.http import HttpRequest

from tssite.progress.together import (
    ChildLearned,
    Device,
    GroupMember,
    LearningGroup,
    Siyum,
    WeeklyGoal,
)


class _ReadOnly[M: models.Model](admin.ModelAdmin[M]):
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: M | None = None) -> bool:
        return False


class GroupMemberInline(admin.TabularInline[GroupMember, LearningGroup]):
    model = GroupMember
    extra = 0
    raw_id_fields = ["user"]
    can_delete = False

    def has_add_permission(
        self, request: HttpRequest, obj: LearningGroup | None = None
    ) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: LearningGroup | None = None
    ) -> bool:
        return False


@admin.register(LearningGroup)
class LearningGroupAdmin(_ReadOnly[LearningGroup]):
    list_display = ["name", "kind", "owner", "leaderboard_opt_in", "created_at"]
    list_filter = ["kind", "leaderboard_opt_in"]
    raw_id_fields = ["owner", "schedule"]
    inlines = [GroupMemberInline]


@admin.register(ChildLearned)
class ChildLearnedAdmin(_ReadOnly[ChildLearned]):
    list_display = ["member", "unit", "completed_on"]
    raw_id_fields = ["member", "unit"]


@admin.register(WeeklyGoal)
class WeeklyGoalAdmin(_ReadOnly[WeeklyGoal]):
    list_display = ["user", "perakim_per_week", "minutes_per_week", "active"]
    raw_id_fields = ["user"]


@admin.register(Siyum)
class SiyumAdmin(_ReadOnly[Siyum]):
    list_display = ["user", "book", "completed_on", "shared"]
    raw_id_fields = ["user", "book", "schedule"]


@admin.register(Device)
class DeviceAdmin(_ReadOnly[Device]):
    list_display = ["user", "platform", "enabled", "last_seen_at"]
    list_filter = ["platform", "enabled"]
    raw_id_fields = ["user"]
    # The token is a secret address for the learner's phone
    exclude = ["push_token"]
