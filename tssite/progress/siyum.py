"""Siyum celebrations (S2) and gentle weekly goals (S1), spec 71.

A siyum happens when every perek of a ספר has been marked learned at least once
since the learner's previous siyum of that ספר (so finishing it a second time is
a second siyum). `check_siyum` runs right after a "mark learned"; it creates at
most one Siyum per finish. The date is the learner's local date of the mark, so
a ספר finished offline on Shabbat is recorded the day they next mark it.

A weekly goal is optional and never "failed": the page shows how far this week
has got, and a check mark once it is reached.

Both are off until SIYUM_ENABLED / WEEKLY_GOALS_ENABLED are set (decision D-21
covers how much of this is shown in groups).
"""

import datetime
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction

from tssite.library.api import Unit
from tssite.media.api import Recording
from tssite.progress.models import UnitCompletion
from tssite.progress.streaks import sunday_of, week_totals
from tssite.progress.together import Siyum, WeeklyGoal

MAX_GOAL_PERAKIM = 50
MAX_GOAL_MINUTES = 3000


def check_siyum(user: User, unit_id: int, day: datetime.date) -> Siyum | None:
    """The new Siyum if marking `unit_id` just finished its ספר, else None."""
    book_id = Unit.objects.filter(pk=unit_id).values_list("book", flat=True).first()
    if book_id is None:
        return None
    units = set(Unit.objects.filter(book_id=book_id).values_list("pk", flat=True))
    if not units:
        return None
    with transaction.atomic():
        previous = (
            Siyum.objects.select_for_update()
            .filter(user=user, book_id=book_id)
            .order_by("-created_at", "-id")
            .first()
        )
        completions = UnitCompletion.objects.filter(user=user, unit__in=units)
        if previous is not None:
            completions = completions.filter(completed_at__gt=previous.created_at)
        learned = set(completions.values_list("unit", flat=True))
        if learned != units:
            return None
        return Siyum.objects.create(user=user, book_id=book_id, completed_on=day)


def siyumim_for(user: User) -> list[Siyum]:
    return list(Siyum.objects.filter(user=user).select_related("book"))


def siyum_of(user: User, siyum_id: int) -> Siyum | None:
    """The learner's own siyum (None for anyone else's)."""
    return Siyum.objects.filter(user=user, pk=siyum_id).select_related("book").first()


def save_certificate(
    siyum: Siyum, name: str, formula: str, shared: bool | None = None
) -> Siyum:
    if formula not in Siyum.Formula.values:
        raise ValueError(f"unknown formula {formula!r}")
    siyum.certificate_name = name.strip()[:120]
    siyum.formula = formula
    fields = ["certificate_name", "formula"]
    if shared is not None:
        siyum.shared = shared
        fields.append("shared")
    siyum.save(update_fields=fields)
    return siyum


@dataclass(frozen=True)
class GoalProgress:
    """This week against the learner's goal."""

    perakim_goal: int
    perakim_done: int
    minutes_goal: int | None
    minutes_done: int

    @property
    def reached(self) -> bool:
        perakim = self.perakim_done >= self.perakim_goal
        minutes = self.minutes_goal is None or self.minutes_done >= self.minutes_goal
        return perakim and minutes

    @property
    def percent(self) -> int:
        if self.perakim_goal <= 0:
            return 100
        return min(100, self.perakim_done * 100 // self.perakim_goal)


def goal_of(user: User) -> WeeklyGoal | None:
    return WeeklyGoal.objects.filter(user=user, active=True).first()


def save_goal(user: User, perakim: int, minutes: int | None) -> WeeklyGoal:
    if not 1 <= perakim <= MAX_GOAL_PERAKIM:
        raise ValueError("perakim must be between 1 and 50")
    if minutes is not None and not 1 <= minutes <= MAX_GOAL_MINUTES:
        raise ValueError("minutes must be between 1 and 3000")
    goal, _ = WeeklyGoal.objects.update_or_create(
        user=user,
        defaults={
            "perakim_per_week": perakim,
            "minutes_per_week": minutes,
            "active": True,
        },
    )
    return goal


def clear_goal(user: User) -> None:
    WeeklyGoal.objects.filter(user=user).update(active=False)


def goal_progress(user: User, today: datetime.date) -> GoalProgress | None:
    """This week (Sunday to Shabbat) against the goal; None without a goal."""
    goal = goal_of(user)
    if goal is None:
        return None
    totals = week_totals(user, sunday_of(today))
    return GoalProgress(
        perakim_goal=goal.perakim_per_week,
        perakim_done=totals.perakim,
        minutes_goal=goal.minutes_per_week,
        minutes_done=totals.minutes,
    )


def check_siyum_for_recording(
    user: User, recording_id: int, day: datetime.date
) -> Siyum | None:
    """`check_siyum` for the perek of a recording (what "mark learned" posts)."""
    unit_id = (
        Recording.objects.filter(pk=recording_id)
        .values_list("part__unit", flat=True)
        .first()
    )
    if unit_id is None:
        return None
    return check_siyum(user, unit_id, day)
