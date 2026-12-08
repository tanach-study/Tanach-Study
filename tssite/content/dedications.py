"""Dedications: which approved lines a page shows, and the family split of a
sefer (spec 59). The views decide which days count (Shabbat and yom tov roll
back to the learning day before them); this module only reads and writes rows."""

import datetime
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from tssite.content.models import Dedication, LearningShare
from tssite.library.api import Book, Unit

# Honorifics offered with a name, Sephardic forms first (spec 59, "Sephardic first")
HONORIFICS: tuple[tuple[str, str], ...] = (
    ("נ״ע", "נ״ע (נוחו עדן)"),
    ("ע״ה", "ע״ה (עליו השלום)"),
    ("ז״ל", "ז״ל (זכרונו לברכה)"),
    ("זצ״ל", "זצ״ל (זכר צדיק לברכה)"),
    ("", "None"),
)

MAX_TAKER_NAME = 64


@dataclass(frozen=True)
class DedicationLine:
    kind: str
    kind_label: str
    honoree_name: str
    honoree_hebrew_name: str
    honorific: str
    text: str
    dedicated_by: str
    scope: str
    # The Shabbat or yom tov the line was for, when it shows on the day before
    for_rest_day: datetime.date | None


def _line(row: Dedication, rest_day: datetime.date | None = None) -> DedicationLine:
    return DedicationLine(
        kind=row.kind,
        kind_label=row.get_kind_display(),
        honoree_name=row.honoree_name,
        honoree_hebrew_name=row.honoree_hebrew_name,
        honorific=row.honorific,
        text=row.text,
        dedicated_by=row.dedicated_by,
        scope=row.scope,
        for_rest_day=rest_day,
    )


def _approved() -> Q:
    return Q(status=Dedication.Approval.APPROVED, personal=False)


def dedications_for(
    *,
    days: Sequence[datetime.date] = (),
    schedule_ids: Iterable[object] = (),
    unit_ids: Iterable[int] = (),
    book_ids: Iterable[int] = (),
) -> list[DedicationLine]:
    """The approved sponsorships for a page.

    `days` is the learning day first, then any Shabbat or yom tov after it whose
    dedications this learning day carries. A site-wide day dedication matches any
    of `days`; a schedule's day dedication also needs one of `schedule_ids`. Perek
    and sefer dedications match `unit_ids` and `book_ids`. Pending, declined and
    personal rows never show.
    """
    day_list = list(days)
    schedules = list(schedule_ids)
    match = Q(scope=Dedication.Scope.PEREK, unit_id__in=list(unit_ids)) | Q(
        scope=Dedication.Scope.SEFER, book_id__in=list(book_ids)
    )
    if day_list:
        match |= Q(scope=Dedication.Scope.DAY, day__in=day_list)
        if schedules:
            match |= Q(
                scope=Dedication.Scope.SCHEDULE_DAY,
                day__in=day_list,
                schedule_id__in=schedules,
            )
    order = {Dedication.Scope.SCHEDULE_DAY: 0, Dedication.Scope.DAY: 1}
    order.update({Dedication.Scope.PEREK: 2, Dedication.Scope.SEFER: 3})
    rows = sorted(
        Dedication.objects.filter(_approved() & match),
        key=lambda r: (order.get(Dedication.Scope(r.scope), 9), r.id),
    )
    first = day_list[0] if day_list else None
    return [
        _line(row, row.day if row.day and first and row.day != first else None)
        for row in rows
    ]


def unit_and_book(
    sefer: str, perek: str, corpora: Sequence[str]
) -> tuple[int, int] | None:
    """The (unit id, book id) of a perek in these corpora, if it is in the library."""
    found = (
        Unit.objects.filter(
            book__slug=sefer, slug=perek, book__group__corpus__key__in=list(corpora)
        )
        .values_list("id", "book_id")
        .first()
    )
    return (found[0], found[1]) if found else None


def create_personal(
    *,
    user: User,
    book: Book,
    kind: str,
    honoree_name: str,
    honoree_hebrew_name: str,
    honorific: str,
    dedicated_by: str,
    unit_ids: Sequence[int] | None = None,
) -> Dedication:
    """A personal dedication of a sefer, with one open share per perek (or per
    perek of `unit_ids`, for a schedule range)."""
    units = Unit.objects.filter(book=book).order_by("sequence", "id")
    if unit_ids is not None:
        units = units.filter(id__in=list(unit_ids))
    with transaction.atomic():
        dedication = Dedication.objects.create(
            personal=True,
            kind=kind,
            scope=Dedication.Scope.SEFER,
            book=book,
            honoree_name=honoree_name,
            honoree_hebrew_name=honoree_hebrew_name,
            honorific=honorific,
            dedicated_by=dedicated_by,
            # Personal lines only show on their own share page
            status=Dedication.Approval.APPROVED,
            created_by=user,
        )
        LearningShare.objects.bulk_create(
            [LearningShare(dedication=dedication, unit=unit) for unit in units]
        )
    return dedication


def take_share(
    dedication: Dedication, unit_id: int, user: User, name: str
) -> LearningShare | None:
    """Give an open perek of the split to this learner; None if it is taken."""
    clean = " ".join(name.split())[:MAX_TAKER_NAME]
    try:
        with transaction.atomic():
            share = (
                LearningShare.objects.select_for_update()
                .filter(dedication=dedication, unit_id=unit_id)
                .first()
            )
            if share is None or share.taken_by_user_id is not None:
                return None
            share.taken_by_user = user
            share.taken_by_name = clean
            share.taken_at = timezone.now()
            share.save(update_fields=["taken_by_user", "taken_by_name", "taken_at"])
            return share
    except IntegrityError:
        return None
