"""Learning together (spec 72): groups with an invite link, members' progress
with a hide option, and a group goal.

Plain functions over the Release 11 models; the views are in web/views/groups.py.
A member who hides their progress is left out of every list *and* every total, so
a chavruta of two cannot work out the other's numbers. Progress counts the
perakim a member marked learned since they joined (repeats included); children in
family mode count what their parent marked for them (`ChildLearned`).

Off until GROUPS_ENABLED (decision D-21).
"""

import datetime
import uuid
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Sum

from tssite.progress.models import LearningDay, UnitCompletion
from tssite.progress.streaks import sunday_of
from tssite.progress.together import ChildLearned, GroupMember, LearningGroup
from tssite.schedules.api import Schedule

MAX_GROUPS_PER_OWNER = 20
MAX_MEMBERS = 500
Role = GroupMember.Role


class GroupError(Exception):
    """Something the learner can fix (a message for the page)."""


def create_group(
    owner: User, name: str, kind: str, schedule: Schedule | None = None
) -> LearningGroup:
    name = name.strip()
    if not name:
        raise GroupError("Give the group a name.")
    if kind not in LearningGroup.Kind.values:
        raise GroupError("Pick what kind of group it is.")
    if LearningGroup.objects.filter(owner=owner).count() >= MAX_GROUPS_PER_OWNER:
        raise GroupError("You already run 20 groups.")
    with transaction.atomic():
        group = LearningGroup.objects.create(
            name=name[:120], kind=kind, owner=owner, schedule=schedule
        )
        GroupMember.objects.create(
            group=group,
            user=owner,
            role=Role.PARENT if kind == LearningGroup.Kind.FAMILY else Role.OWNER,
        )
    return group


def groups_of(user: User) -> list[LearningGroup]:
    """The groups the learner belongs to (as an adult member)."""
    return list(
        LearningGroup.objects.filter(members__user=user)
        .distinct()
        .select_related("schedule")
        .order_by("name")
    )


def membership(user: User, group_id: uuid.UUID) -> GroupMember | None:
    """The learner's own (adult) membership of a group, or None."""
    return (
        GroupMember.objects.filter(group_id=group_id, user=user)
        .exclude(role=Role.CHILD)
        .select_related("group", "group__schedule")
        .first()
    )


def group_by_token(token: uuid.UUID) -> LearningGroup | None:
    return LearningGroup.objects.filter(invite_token=token).first()


def join(user: User, token: uuid.UUID) -> GroupMember:
    group = group_by_token(token)
    if group is None:
        raise GroupError("That invite link isn't valid any more.")
    existing = membership(user, group.pk)
    if existing is not None:
        return existing
    if group.members.count() >= MAX_MEMBERS:
        raise GroupError("This group is full.")
    role = Role.PARENT if group.kind == LearningGroup.Kind.FAMILY else Role.MEMBER
    try:
        with transaction.atomic():
            return GroupMember.objects.create(group=group, user=user, role=role)
    except IntegrityError:
        found = membership(user, group.pk)
        if found is None:
            raise
        return found


def leave(user: User, group: LearningGroup) -> None:
    """Leave a group (with any child rows the learner holds in it). When the owner
    leaves, the longest-standing adult member takes over; with nobody left the
    group is deleted."""
    with transaction.atomic():
        GroupMember.objects.filter(group=group, user=user).delete()
        if group.owner_id != user.pk:
            return
        heir = (
            GroupMember.objects.filter(group=group)
            .exclude(role=Role.CHILD)
            .order_by("joined_at", "id")
            .first()
        )
        if heir is None:
            group.delete()
            return
        group.owner = heir.user
        group.save(update_fields=["owner"])
        if heir.role == Role.MEMBER:
            heir.role = Role.OWNER
            heir.save(update_fields=["role"])


def set_hidden(member: GroupMember, hidden: bool) -> None:
    member.hide_progress = hidden
    member.save(update_fields=["hide_progress"])


def new_invite(group: LearningGroup) -> uuid.UUID:
    """A new invite link; the old one stops working."""
    group.invite_token = uuid.uuid4()
    group.save(update_fields=["invite_token"])
    return group.invite_token


def remove_member(group: LearningGroup, member_id: int) -> bool:
    """The owner removes someone (never themselves; they leave instead)."""
    return (
        GroupMember.objects.filter(group=group, pk=member_id)
        .exclude(user=group.owner, role__in=[Role.OWNER, Role.PARENT])
        .delete()[0]
        > 0
    )


def set_goal(group: LearningGroup, perakim: int | None, label: str) -> None:
    if perakim is not None and not 1 <= perakim <= 100_000:
        raise GroupError("A group goal is between 1 and 100,000 perakim.")
    group.goal_perakim = perakim
    group.goal_label = label.strip()[:120]
    group.save(update_fields=["goal_perakim", "goal_label"])


@dataclass(frozen=True)
class MemberProgress:
    member_id: int
    name: str
    role: str
    perakim: int  # since joining
    this_week: int
    is_me: bool
    child: bool


@dataclass(frozen=True)
class GroupProgress:
    members: list[MemberProgress]
    hidden: int  # members who keep their progress private
    total: int  # the visible members' perakim since joining
    goal: int | None

    @property
    def goal_percent(self) -> int:
        if not self.goal:
            return 0
        return min(100, self.total * 100 // self.goal)


def _name(member: GroupMember) -> str:
    if member.display_name:
        return member.display_name
    user = member.user
    return user.get_full_name() or user.get_username()


def group_progress(
    group: LearningGroup, viewer: User, today: datetime.date
) -> GroupProgress:
    """Each visible member's perakim since joining and this week. A learner always
    sees their own row, hidden or not."""
    sunday = sunday_of(today)
    members = list(group.members.select_related("user"))
    rows: list[MemberProgress] = []
    hidden = 0
    total = 0
    for member in members:
        is_me = member.user_id == viewer.pk and member.role != Role.CHILD
        if member.hide_progress and not is_me:
            hidden += 1
            continue
        if member.role == Role.CHILD:
            learned = ChildLearned.objects.filter(member=member)
            perakim = learned.count()
            week = learned.filter(completed_on__gte=sunday).count()
        else:
            perakim = UnitCompletion.objects.filter(
                user=member.user, completed_at__gte=member.joined_at
            ).count()
            # The learner's own local days, like My learning
            week = int(
                LearningDay.objects.filter(user=member.user, day__gte=sunday).aggregate(
                    n=Sum("units_learned")
                )["n"]
                or 0
            )
        if not member.hide_progress:
            total += perakim
        rows.append(
            MemberProgress(
                member_id=member.pk,
                name=_name(member),
                role=member.role,
                perakim=perakim,
                this_week=week,
                is_me=is_me,
                child=member.role == Role.CHILD,
            )
        )
    return GroupProgress(
        members=rows, hidden=hidden, total=total, goal=group.goal_perakim
    )


# Leaderboards (S23): only when the owner opted in *and* GROUP_LEADERBOARDS_ENABLED
# is on (D-21); only adult members who did not hide their progress take part.


@dataclass(frozen=True)
class Standing:
    rank: int
    name: str
    this_week: int
    is_me: bool


def set_leaderboard(group: LearningGroup, on: bool) -> None:
    group.leaderboard_opt_in = on
    group.save(update_fields=["leaderboard_opt_in"])


def leaderboard(
    group: LearningGroup, viewer: User, today: datetime.date
) -> list[Standing] | None:
    """This week's standings, or None when the group has not opted in."""
    if not group.leaderboard_opt_in:
        return None
    progress = group_progress(group, viewer, today)
    hidden_ids = set(
        group.members.filter(hide_progress=True).values_list("pk", flat=True)
    )
    entries = sorted(
        (m for m in progress.members if not m.child and m.member_id not in hidden_ids),
        key=lambda m: (-m.this_week, m.name),
    )
    standings: list[Standing] = []
    rank = 0
    previous: int | None = None
    for position, entry in enumerate(entries, start=1):
        if entry.this_week != previous:
            rank = position
            previous = entry.this_week
        standings.append(Standing(rank, entry.name, entry.this_week, entry.is_me))
    return standings


# Family mode (S25): a parent adds their children by name (no child accounts in
# v1, D-21 and COPPA) and marks the perakim they learned.

MAX_CHILDREN = 12


def add_child(parent: GroupMember, name: str) -> GroupMember:
    group = parent.group
    if group.kind != LearningGroup.Kind.FAMILY or parent.role == Role.CHILD:
        raise GroupError("Children can be added only in a family group.")
    name = name.strip()[:80]
    if not name:
        raise GroupError("Write the child's name.")
    children = GroupMember.objects.filter(
        group=group, user=parent.user, role=Role.CHILD
    )
    if children.count() >= MAX_CHILDREN:
        raise GroupError("That's the most children one parent can add.")
    if children.filter(display_name=name).exists():
        raise GroupError("You already added a child with that name.")
    return GroupMember.objects.create(
        group=group, user=parent.user, role=Role.CHILD, display_name=name
    )


def child_of(parent: GroupMember, child_id: int) -> GroupMember | None:
    """One of the parent's own children in this group."""
    return GroupMember.objects.filter(
        group=parent.group, user=parent.user, role=Role.CHILD, pk=child_id
    ).first()


def mark_child_learned(
    child: GroupMember, unit_id: int, day: datetime.date
) -> ChildLearned:
    return ChildLearned.objects.create(member=child, unit_id=unit_id, completed_on=day)


def child_recent(child: GroupMember, limit: int = 5) -> list[ChildLearned]:
    return list(
        ChildLearned.objects.filter(member=child)
        .select_related("unit", "unit__book")
        .order_by("-completed_on", "-id")[:limit]
    )
