"""Release 11 (spec 69): learning together, weekly goals, siyumim and devices.

All of it belongs to learners and is read and written only under /accounts/.
Deleting an account deletes the learner's goals, siyumim and devices, their
memberships, and the groups they own (CASCADE).

Nothing here is visible until its flag is on (GROUPS_ENABLED, SIYUM_ENABLED,
WEEKLY_GOALS_ENABLED, PUSH_ENABLED; see tsAdmin/settings.py). Leaderboards and
family mode wait on decision D-21; the app's push tokens on D-19.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Now

from tssite.library.api import Book, Unit
from tssite.schedules.api import Schedule


class LearningGroup(models.Model):
    """A chavruta, a family, a shul or a class learning together (spec 72).

    Called `Group` in the spec; renamed so it is never confused with Django's
    permission groups (`auth.Group`)."""

    class Kind(models.TextChoices):
        CHAVRUTA = "chavruta", "Chavruta"
        FAMILY = "family", "Family"
        SHUL = "shul", "Shul"
        CLASS = "class", "Class"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    # May be Hebrew
    name = models.CharField(max_length=120)
    kind = models.CharField(
        max_length=16,
        choices=Kind.choices,
        default=Kind.CHAVRUTA,
        db_default="chavruta",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="owned_learning_groups",
        on_delete=models.CASCADE,
    )
    # The schedule the group learns on (a featured one or the owner's own)
    schedule = models.ForeignKey(
        Schedule,
        related_name="learning_groups",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    # In the invite link (/g/<token>/); a new one can be made to close old links
    invite_token = models.UUIDField(default=uuid.uuid4, unique=True)
    # Leaderboards only when the owner opts in (D-21; S23)
    leaderboard_opt_in = models.BooleanField(default=False, db_default=False)
    # An optional group goal ("finish נביאים together"): a number of perakim
    goal_perakim = models.PositiveIntegerField(null=True, blank=True)
    goal_label = models.CharField(max_length=120, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class GroupMember(models.Model):
    """A learner in a group. A *child* in family mode has no account of their own
    in v1 (D-21, COPPA): the row belongs to the parent's account (`user`) and the
    child is named by `display_name`; their learning is `ChildLearned`."""

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MEMBER = "member", "Member"
        PARENT = "parent", "Parent"
        CHILD = "child", "Child"

    id = models.BigAutoField(primary_key=True)
    group = models.ForeignKey(
        LearningGroup, related_name="members", on_delete=models.CASCADE
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="group_memberships",
        on_delete=models.CASCADE,
    )
    role = models.CharField(
        max_length=8, choices=Role.choices, default=Role.MEMBER, db_default="member"
    )
    display_name = models.CharField(
        max_length=80, blank=True, default="", db_default=""
    )
    hide_progress = models.BooleanField(default=False, db_default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined_at", "id"]
        constraints = [
            # One membership per account per group; a parent may also hold
            # several child rows in their family group
            models.UniqueConstraint(
                fields=["group", "user"],
                condition=~models.Q(role="child"),
                name="one_membership_per_user",
            ),
            models.UniqueConstraint(
                fields=["group", "user", "display_name"],
                condition=models.Q(role="child"),
                name="one_child_per_name",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.display_name or self.user_id} in {self.group_id}"


class ChildLearned(models.Model):
    """A perek a child learned, marked by their parent (family mode, S25)."""

    id = models.BigAutoField(primary_key=True)
    member = models.ForeignKey(
        GroupMember, related_name="child_learned", on_delete=models.CASCADE
    )
    unit = models.ForeignKey(Unit, related_name="+", on_delete=models.CASCADE)
    # The parent's local date
    completed_on = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["completed_on", "id"]

    def __str__(self) -> str:
        return f"child {self.member_id} learned {self.unit_id}"


class WeeklyGoal(models.Model):
    """An optional weekly goal shown next to the streak (S1). Never 'failed'."""

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, related_name="weekly_goal", on_delete=models.CASCADE
    )
    perakim_per_week = models.PositiveSmallIntegerField(default=5, db_default=5)
    minutes_per_week = models.PositiveIntegerField(null=True, blank=True)
    active = models.BooleanField(default=True, db_default=True)

    def __str__(self) -> str:
        return f"{self.user_id}: {self.perakim_per_week} perakim a week"


class Siyum(models.Model):
    """A finished ספר (or schedule), with its certificate (S2)."""

    class Formula(models.TextChoices):
        # Sephardic first
        TIZKU = "tizku", "תזכו למצוות"
        YASHER = "yasher", "יישר כחכם"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="siyumim", on_delete=models.CASCADE
    )
    book = models.ForeignKey(
        Book, related_name="+", on_delete=models.SET_NULL, null=True, blank=True
    )
    schedule = models.ForeignKey(
        Schedule, related_name="+", on_delete=models.SET_NULL, null=True, blank=True
    )
    # The learner's local date of the last perek (on Shabbat learning offline,
    # the day they next mark it)
    completed_on = models.DateField()
    # As the learner types it (may be Hebrew)
    certificate_name = models.CharField(
        max_length=120, blank=True, default="", db_default=""
    )
    formula = models.CharField(
        max_length=8, choices=Formula.choices, default=Formula.TIZKU, db_default="tizku"
    )
    shared = models.BooleanField(default=False, db_default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())

    class Meta:
        ordering = ["-completed_on", "-id"]
        verbose_name_plural = "siyumim"

    def __str__(self) -> str:
        return f"{self.user_id} finished {self.book_id or self.schedule_id}"


class Device(models.Model):
    """A phone or browser that can get push reminders (spec 70). The token is an
    APNs/FCM token from the app, or a Web Push subscription (JSON) from a browser."""

    class Platform(models.TextChoices):
        IOS = "ios", "iOS"
        ANDROID = "android", "Android"
        WEB = "web", "Web"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="devices", on_delete=models.CASCADE
    )
    platform = models.CharField(max_length=8, choices=Platform.choices)
    push_token = models.TextField()
    enabled = models.BooleanField(default=True, db_default=True)
    # The learner's local date of the last daily push (one a day)
    last_push_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_seen_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "platform", "push_token"], name="one_row_per_device"
            )
        ]

    def __str__(self) -> str:
        return f"{self.platform} device of {self.user_id}"
