"""'Your year in Tanach' (spec 80, S28): a learner's Hebrew year, from Rosh
Hashana to the next, counted from what they marked learned and listened to.
Private; the share card carries numbers only, no name.

The recap of a year is ready the day after Simchat Torah of the next one (24
Tishrei in the diaspora), moved past Shabbat, so any message about it never goes
out on Shabbat or yom tov. Nothing sends it yet; see `recap_ready_on`.
"""

import datetime
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db.models import Count, Q, Sum

from tssite.library.api import SEFER_NAMES, gematriya
from tssite.progress.models import LearningDay, UnitCompletion
from tssite.progress.streaks import compute_streak, is_rest_day
from tssite.schedules.api import rosh_hashana

_COUNTS = Q(units_learned__gt=0) | Q(
    listened_seconds__gte=LearningDay.COUNTS_AFTER_SECONDS
)


@dataclass(frozen=True)
class BookCount:
    slug: str
    name: str
    hebrew: str
    perakim: int


@dataclass(frozen=True)
class YearRecap:
    hebrew_year: int
    label: str  # "תשפ״ז"
    start: datetime.date
    end: datetime.date  # the last day (Erev Rosh Hashana)
    perakim: int  # marks, counting a perek learned twice twice
    different_perakim: int
    minutes: int
    days: int
    best_streak: int
    books: tuple[BookCount, ...]

    @property
    def empty(self) -> bool:
        return not (self.perakim or self.minutes or self.days)


def year_label(hebrew_year: int) -> str:
    return gematriya(hebrew_year % 1000)


def year_bounds(hebrew_year: int) -> tuple[datetime.date, datetime.date]:
    start = rosh_hashana(hebrew_year)
    return start, rosh_hashana(hebrew_year + 1) - datetime.timedelta(days=1)


def year_recap(user: User, hebrew_year: int) -> YearRecap:
    start, end = year_bounds(hebrew_year)
    days = LearningDay.objects.filter(user=user, day__gte=start, day__lte=end)
    totals = days.aggregate(seconds=Sum("listened_seconds"))
    counted = set(days.filter(_COUNTS).values_list("day", flat=True))
    streak = compute_streak(counted, end) if counted else None
    # A completion's day is its UTC date; at the edges of the year that can be a
    # day off, which a yearly recap can live with.
    completions = UnitCompletion.objects.filter(
        user=user, completed_at__date__gte=start, completed_at__date__lte=end
    )
    by_book = (
        completions.values("unit__book__slug", "unit__book__title")
        .annotate(perakim=Count("unit", distinct=True))
        .order_by("-perakim", "unit__book__slug")
    )
    return YearRecap(
        hebrew_year=hebrew_year,
        label=year_label(hebrew_year),
        start=start,
        end=end,
        perakim=completions.count(),
        different_perakim=completions.values("unit").distinct().count(),
        minutes=int(totals["seconds"] or 0) // 60,
        days=len(counted),
        best_streak=streak.best if streak else 0,
        books=tuple(
            BookCount(
                slug=str(row["unit__book__slug"]),
                name=str(row["unit__book__title"]),
                hebrew=SEFER_NAMES.get(str(row["unit__book__slug"]), ""),
                perakim=int(row["perakim"]),
            )
            for row in by_book
        ),
    )


def recap_ready_on(hebrew_year: int) -> datetime.date:
    """The day after Simchat Torah of the following year (diaspora), or the next
    day that is not Shabbat or yom tov."""
    day = rosh_hashana(hebrew_year + 1) + datetime.timedelta(days=23)
    while is_rest_day(day):
        day += datetime.timedelta(days=1)
    return day
