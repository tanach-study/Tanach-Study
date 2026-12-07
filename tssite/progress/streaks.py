"""Streaks and the totals on "My learning".

A day counts when the learner listened to a minute or more or marked a perek
learned (`LearningDay.counts`). A streak is the run of counted days up to today;
rest days (Shabbat, the holidays the schedules skip, and the learner's
schedule pauses) neither break it nor are needed for it, and a rest day the
learner did learn on still counts. Today not learned yet does not break the
streak either: it is still alive until the day is over.
"""

import datetime
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db.models import Q, Sum

from tssite.progress.models import LearningDay, UnitCompletion
from tssite.schedules.api import is_holiday_skip

SHABBAT = 5
# How far back the best streak looks
HISTORY_DAYS = 3 * 365

type RestDay = Callable[[datetime.date], bool]


def is_rest_day(day: datetime.date) -> bool:
    """Shabbat and the holidays the schedules skip."""
    return day.weekday() == SHABBAT or is_holiday_skip(day)


@dataclass(frozen=True)
class Streak:
    current: int
    best: int
    # Whether today already counts
    today: bool


def compute_streak(
    counted: Iterable[datetime.date],
    today: datetime.date,
    rest_day: RestDay = is_rest_day,
) -> Streak:
    """The current and best streaks from the days that counted."""
    days = {day for day in counted if day <= today}
    if not days:
        return Streak(0, 0, False)

    # Current: walk back from today (or yesterday, if today is not done yet)
    current = 0
    day = today
    if day not in days:
        day -= datetime.timedelta(days=1)
    while True:
        if day in days:
            current += 1
        elif not rest_day(day):
            break
        if (today - day).days > HISTORY_DAYS:
            break
        day -= datetime.timedelta(days=1)

    # Best: walk forward from the first counted day
    best = run = 0
    day = min(days)
    while day <= today:
        if day in days:
            run += 1
            best = max(best, run)
        elif not rest_day(day) and day != today:
            run = 0
        day += datetime.timedelta(days=1)
    return Streak(current, max(best, current), today in days)


# The database version of LearningDay.counts
_COUNTS = Q(units_learned__gt=0) | Q(
    listened_seconds__gte=LearningDay.COUNTS_AFTER_SECONDS
)


def counted_days(user: User, since: datetime.date) -> set[datetime.date]:
    return set(
        LearningDay.objects.filter(_COUNTS, user=user, day__gte=since).values_list(
            "day", flat=True
        )
    )


@dataclass(frozen=True)
class Summary:
    perakim: int  # distinct perakim marked learned
    completions: int  # every "learned", repeats included
    listened_seconds: int
    days: int  # days that counted
    learned_unit_ids: frozenset[int]

    @property
    def hours(self) -> float:
        return round(self.listened_seconds / 3600, 1)


def learning_summary(user: User) -> Summary:
    completions = UnitCompletion.objects.filter(user=user)
    unit_ids = frozenset(completions.values_list("unit", flat=True).distinct())
    totals = LearningDay.objects.filter(user=user).aggregate(
        seconds=Sum("listened_seconds")
    )
    days = LearningDay.objects.filter(_COUNTS, user=user).count()
    return Summary(
        perakim=len(unit_ids),
        completions=completions.count(),
        listened_seconds=int(totals["seconds"] or 0),
        days=days,
        learned_unit_ids=unit_ids,
    )


def streak_for(
    user: User, today: datetime.date, extra_rest: Iterable[datetime.date] = ()
) -> Streak:
    """The learner's streak as of their `today` (`extra_rest`: their schedule's
    paused days)."""
    paused = set(extra_rest)

    def rest(day: datetime.date) -> bool:
        return day in paused or is_rest_day(day)

    since = today - datetime.timedelta(days=HISTORY_DAYS)
    return compute_streak(counted_days(user, since), today, rest)


def sunday_of(day: datetime.date) -> datetime.date:
    """The Sunday that starts the (Sunday to Saturday) week `day` is in."""
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def week_of(user: User, today: datetime.date) -> list[tuple[datetime.date, bool, bool]]:
    """Sunday to Saturday of this week: (day, counted, rest day)."""
    return week_starting(user, sunday_of(today))


def week_starting(
    user: User, sunday: datetime.date
) -> list[tuple[datetime.date, bool, bool]]:
    """The seven days from `sunday`: (day, counted, rest day)."""
    days = [sunday + datetime.timedelta(days=n) for n in range(7)]
    counted = counted_days(user, sunday) & set(days)
    return [(day, day in counted, is_rest_day(day)) for day in days]


@dataclass(frozen=True)
class WeekTotals:
    perakim: int  # perakim marked learned that week (repeats included)
    listened_seconds: int
    days: int  # days that counted

    @property
    def minutes(self) -> int:
        return self.listened_seconds // 60


def week_totals(user: User, sunday: datetime.date) -> WeekTotals:
    """What the learner did from `sunday` to the Saturday after it. Both "My
    learning" and the weekly email read it, so their numbers always agree."""
    saturday = sunday + datetime.timedelta(days=6)
    rows = LearningDay.objects.filter(user=user, day__gte=sunday, day__lte=saturday)
    totals = rows.aggregate(seconds=Sum("listened_seconds"), units=Sum("units_learned"))
    return WeekTotals(
        perakim=int(totals["units"] or 0),
        listened_seconds=int(totals["seconds"] or 0),
        days=rows.filter(_COUNTS).count(),
    )


def last_counted_day(user: User) -> datetime.date | None:
    """The most recent day that counted, if any."""
    return (
        LearningDay.objects.filter(_COUNTS, user=user)
        .order_by("-day")
        .values_list("day", flat=True)
        .first()
    )
