"""Review mode (S27, spec 62): perakim come back a week and a month after the
learner marked them learned, as a few flashcards.

A simple Leitner: marking learned makes the perek due on `learned_on + 7`;
"good" then moves it to `learned_on + 30` (or tomorrow, if that has passed),
and "good" again finishes it; "again" brings it back in two days. Every date
is the learner's local date, and one that falls on שבת or יום טוב moves to the
next learning day. Nothing here sends or prompts: Today shows the card only on
learning days, and the review page opens only when the learner opens it.

All of it is behind `REVIEW_ENABLED` (off; D-18 decides who writes the cards).
"""

import datetime
from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Q

from tssite.content.api import CardView, RecapView, cards_for_units, recaps_for_units
from tssite.library.api import Unit, perek_name
from tssite.progress.models import ReviewItem, ReviewResult
from tssite.progress.streaks import is_rest_day

FIRST_REVIEW_DAYS = 7
SECOND_REVIEW_DAYS = 30
AGAIN_DAYS = 2
# Never more than this many cards a day: short and kind (J13)
CARDS_A_DAY = 5


def review_enabled() -> bool:
    return bool(settings.REVIEW_ENABLED)


def next_learning_day(day: datetime.date) -> datetime.date:
    """The day itself, or the first day after it that is not שבת or יום טוב."""
    while is_rest_day(day):
        day += datetime.timedelta(days=1)
    return day


def review_dates(learned_on: datetime.date) -> tuple[datetime.date, datetime.date]:
    """The two reviews a perek learned on `learned_on` gets, if each is done on
    time: a week later and a month later, both moved off rest days."""
    return (
        next_learning_day(learned_on + datetime.timedelta(days=FIRST_REVIEW_DAYS)),
        next_learning_day(learned_on + datetime.timedelta(days=SECOND_REVIEW_DAYS)),
    )


def schedule_review(user: User, unit_id: int, learned_on: datetime.date) -> None:
    """Start (or restart) the reviews of a perek just marked learned."""
    first, _ = review_dates(learned_on)
    ReviewItem.objects.update_or_create(
        user=user,
        unit_id=unit_id,
        defaults={
            "learned_on": learned_on,
            "due_on": first,
            "interval_days": FIRST_REVIEW_DAYS,
            "reps": 0,
            "last_result": None,
        },
    )


def answer_review(
    user: User, unit_id: int, result: ReviewResult, today: datetime.date
) -> ReviewItem | None:
    """Record the learner's answer to a due perek. None if it is not theirs."""
    item = ReviewItem.objects.filter(user=user, unit_id=unit_id).first()
    if item is None:
        return None
    tomorrow = today + datetime.timedelta(days=1)
    if result == ReviewResult.AGAIN:
        item.due_on = next_learning_day(today + datetime.timedelta(days=AGAIN_DAYS))
    elif item.interval_days < SECOND_REVIEW_DAYS:
        learned_on = item.learned_on or today
        second = learned_on + datetime.timedelta(days=SECOND_REVIEW_DAYS)
        item.due_on = next_learning_day(max(second, tomorrow))
        item.interval_days = SECOND_REVIEW_DAYS
        item.reps += 1
    else:
        item.due_on = None
        item.reps += 1
    item.last_result = result
    item.save()
    return item


@dataclass(frozen=True)
class DueReview:
    unit_id: int
    sefer: str
    perek: str
    title: str
    hebrew: str
    cards: tuple[CardView, ...]
    recap: RecapView | None

    @property
    def url(self) -> str:
        return f"/tanach-study/perakim/{self.sefer}/{self.perek}/"


def due_reviews(
    user: User, today: datetime.date, cards: int = CARDS_A_DAY
) -> list[DueReview]:
    """The perakim due by `today` that have published cards, oldest first,
    whole perakim up to `cards` cards (at least one perek)."""
    items = list(
        ReviewItem.objects.filter(user=user, due_on__lte=today)
        .filter(~Q(due_on=None))
        .order_by("due_on", "id")[:50]
    )
    unit_ids = [i.unit_id for i in items]
    by_unit = cards_for_units(unit_ids)
    recaps = recaps_for_units(unit_ids)
    units = {
        u.pk: u for u in Unit.objects.filter(pk__in=unit_ids).select_related("book")
    }
    found: list[DueReview] = []
    total = 0
    for item in items:
        unit_cards = by_unit.get(item.unit_id, [])
        unit = units.get(item.unit_id)
        if not unit_cards or unit is None:
            continue
        if found and total + len(unit_cards) > cards:
            break
        total += len(unit_cards)
        found.append(
            DueReview(
                unit_id=unit.pk,
                sefer=unit.book.slug,
                perek=unit.slug,
                title=f"{unit.book.title or unit.book.slug} {unit.slug}",
                hebrew=perek_name(unit.book.slug, unit.slug),
                cards=tuple(unit_cards[:cards]),
                recap=next(iter(recaps.get(unit.pk, [])), None),
            )
        )
    return found


def review_card(user: User, today: datetime.date) -> list[DueReview]:
    """What Today shows: the due reviews, but never on שבת or יום טוב (no
    prompt) and nothing while review is off."""
    if not review_enabled() or is_rest_day(today):
        return []
    return due_reviews(user, today)
