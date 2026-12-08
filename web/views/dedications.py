"""Dedications (spec 59; off until decision D-28 with DEDICATIONS_ENABLED).

- Sponsor a day, a perek or a sefer (/accounts/dedications/sponsor/): the request
  is recorded as pending, the payment provider says where the sponsor goes next
  (the default fake provider takes no money), and the line shows only once staff
  approve it in the admin.
- Learn לעילוי נשמת (/accounts/dedications/new/): a learner dedicates a sefer and
  shares the link; family open the public page (/d/<id>/, the same for every
  visitor, never indexed), sign in, and take perakim
  (/accounts/dedications/<id>/, POST .../take/).
- The dedication line on the perek page and Today (`perek_lines`, `today_lines`).
  A Shabbat or yom tov has no learning, so its dedication shows on the learning
  day before it, and the line says so.
"""

import datetime
import uuid
from collections.abc import Iterable, Sequence

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from tssite.content.api import (
    HONORIFICS,
    Dedication,
    DedicationLine,
    LearningShare,
    create_personal,
    dedications_for,
    payment_provider,
    take_share,
    unit_and_book,
)
from tssite.library.api import Book, Unit, perek_name
from tssite.progress.api import UnitCompletion
from tssite.schedules.api import (
    Schedule,
    is_holiday_skip,
    local_today,
    schedule_day,
    track_of,
)

from .common import Context, render_page
from .private import signed_in_user

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")
NEW_YORK = "America/New_York"
SHABBAT = 5


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return timezone.now()


def enabled() -> bool:
    return bool(settings.DEDICATIONS_ENABLED)


def _require_on() -> None:
    if not enabled():
        raise Http404


def is_rest(day: datetime.date, calendar: str = "diaspora") -> bool:
    return day.weekday() == SHABBAT or is_holiday_skip(day, calendar)


def covered_days(day: datetime.date, calendar: str = "diaspora") -> list[datetime.date]:
    """The learning day, then the Shabbat or yom tov days right after it (their
    dedications show on this day). A rest day itself carries none."""
    if is_rest(day, calendar):
        return []
    days = [day]
    following = day + datetime.timedelta(days=1)
    while is_rest(following, calendar) and len(days) < 4:
        days.append(following)
        following += datetime.timedelta(days=1)
    return days


def _schedule_has_unit(schedule: Schedule, day: datetime.date, unit_id: int) -> bool:
    track = track_of(schedule.track)
    units = None if track.calendar_driven else track.units()
    pauses = list(schedule.schedulepause_set.all())
    plan = schedule_day(schedule, day, pauses, units, schedule.calendar)
    return any(step.unit_id == unit_id for step in plan.steps)


def perek_lines(
    sefer: str, perek: str, now: datetime.datetime | None = None
) -> list[DedicationLine]:
    """The approved dedications for a perek page: the perek's, the sefer's, the
    site's for today (New York), and a schedule's today when this perek is on it.
    The page is the same for every visitor (it is cached for PAGE_CACHE_SECONDS)."""
    if not enabled():
        return []
    found = unit_and_book(sefer, perek, NACH)
    if found is None:
        return []
    unit_id, book_id = found
    now = now or _now()
    days = covered_days(local_today(NEW_YORK, now))
    lines = dedications_for(days=days, unit_ids=[unit_id], book_ids=[book_id])
    schedule_ids = set(
        Dedication.objects.filter(
            status=Dedication.Approval.APPROVED,
            personal=False,
            scope=Dedication.Scope.SCHEDULE_DAY,
            day__gte=now.date() - datetime.timedelta(days=2),
            day__lte=now.date() + datetime.timedelta(days=4),
        ).values_list("schedule_id", flat=True)
    )
    for schedule in Schedule.objects.filter(id__in=schedule_ids):
        day = local_today(schedule.timezone, now)
        covered = covered_days(day, schedule.calendar)
        if covered and _schedule_has_unit(schedule, day, unit_id):
            lines = [
                *[
                    line
                    for line in dedications_for(
                        days=covered, schedule_ids=[schedule.id]
                    )
                    if line.scope == Dedication.Scope.SCHEDULE_DAY
                ],
                *lines,
            ]
    return lines


def today_lines(
    schedule: Schedule, day: datetime.date, unit_ids: Iterable[int], calendar: str
) -> list[DedicationLine]:
    """The approved dedications for one schedule's card on Today."""
    if not enabled():
        return []
    ids = list(unit_ids)
    book_ids = set(Unit.objects.filter(id__in=ids).values_list("book_id", flat=True))
    return dedications_for(
        days=covered_days(day, calendar),
        schedule_ids=[schedule.id],
        unit_ids=ids,
        book_ids=book_ids,
    )


# --- Learn לעילוי נשמת: the family split -------------------------------------------


def _books() -> list[Book]:
    return list(
        Book.objects.filter(group__corpus__key__in=NACH)
        .order_by("group__corpus__sequence", "group__sequence", "sequence")
        .distinct()
    )


PERSONAL_KINDS = [
    (Dedication.Kind.LEILUI_NISHMAT.value, "לעילוי נשמת"),
    (Dedication.Kind.REFUAH.value, "לרפואה שלמה"),
    (Dedication.Kind.ZECHUT.value, "לזכות"),
]


class PersonalForm(forms.Form):
    kind = forms.ChoiceField(choices=PERSONAL_KINDS)
    book = forms.IntegerField()
    honoree_name = forms.CharField(max_length=256, required=False)
    honoree_hebrew_name = forms.CharField(max_length=256, required=False)
    honorific = forms.ChoiceField(choices=list(HONORIFICS), required=False)
    dedicated_by = forms.CharField(max_length=256, required=False)

    def clean(self) -> dict[str, object] | None:
        data = super().clean() or {}
        if not (data.get("honoree_name") or data.get("honoree_hebrew_name")):
            raise forms.ValidationError("Write the name, in Hebrew or English.")
        return data


def _preview(data: dict[str, object], book: Book | None) -> Context:
    return {
        "kind_label": dict(PERSONAL_KINDS).get(str(data.get("kind", "")), ""),
        "honoree_name": data.get("honoree_name", ""),
        "honoree_hebrew_name": data.get("honoree_hebrew_name", ""),
        "honorific": data.get("honorific", ""),
        "dedicated_by": data.get("dedicated_by", ""),
        "book": book,
    }


@login_required
@require_http_methods(["GET", "POST"])
def new(request: HttpRequest) -> HttpResponse:
    """Create a personal dedication: fill in, preview, then save."""
    _require_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    books = _books()
    preview: Context | None = None
    form = PersonalForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        book = next((b for b in books if b.id == data["book"]), None)
        if book is None:
            form.add_error("book", "Choose a sefer from the list.")
        elif request.POST.get("action") != "save":
            preview = _preview(data, book)
        else:
            dedication = create_personal(
                user=user,
                book=book,
                kind=str(data["kind"]),
                honoree_name=str(data["honoree_name"]),
                honoree_hebrew_name=str(data["honoree_hebrew_name"]),
                honorific=str(data["honorific"] or ""),
                dedicated_by=str(data["dedicated_by"]),
            )
            return redirect(f"/accounts/dedications/{dedication.public_id}/?new=1")
    return render_page(
        request,
        "web/dedications/create.html",
        {
            "page_title": "Learn לעילוי נשמת",
            "form": form,
            "books": books,
            "kinds": PERSONAL_KINDS,
            "honorifics": HONORIFICS,
            "preview": preview,
        },
    )


def _share_rows(dedication: Dedication) -> list[Context]:
    """Each perek of the split: who took it (first name as typed) and whether they
    have learned it since taking it."""
    shares = list(
        LearningShare.objects.filter(dedication=dedication).select_related("unit")
    )
    done: set[int] = set()
    for share in shares:
        taker = share.taken_by_user_id
        if taker is None:
            continue
        if UnitCompletion.objects.filter(
            user_id=taker,
            unit_id=share.unit_id,
            completed_at__gte=share.taken_at or dedication.created_at,
        ).exists():
            done.add(share.id)
    book_slug = dedication.book.slug if dedication.book else ""
    return [
        {
            "unit_id": share.unit_id,
            "perek": share.unit.slug,
            "hebrew": perek_name(book_slug, share.unit.slug),
            "url": f"/tanach-study/perakim/{book_slug}/{share.unit.slug}/",
            "taker": share.taken_by_name if share.taken_by_user_id else "",
            "taken": share.taken_by_user_id is not None,
            "done": share.id in done or share.completed_at is not None,
        }
        for share in shares
    ]


def _share_context(dedication: Dedication) -> Context:
    rows = _share_rows(dedication)
    done = sum(1 for r in rows if r["done"])
    return {
        "dedication": dedication,
        "rows": rows,
        "done": done,
        "taken": sum(1 for r in rows if r["taken"]),
        "total": len(rows),
        "finished": bool(rows) and done == len(rows),
        "percent": done * 100 // len(rows) if rows else 0,
    }


def share(request: HttpRequest, public_id: uuid.UUID) -> HttpResponse:
    """The public page of a personal dedication: the same for every visitor
    (it never reads who is asking), unlisted and never indexed."""
    _require_on()
    dedication = get_object_or_404(Dedication, public_id=public_id, personal=True)
    context = _share_context(dedication)
    context["page_title"] = dedication.line()
    context["take_url"] = f"/accounts/dedications/{dedication.public_id}/"
    response = render_page(request, "web/dedications/share.html", context)
    response["X-Robots-Tag"] = "noindex"
    return response


@login_required
@require_http_methods(["GET"])
def manage(request: HttpRequest, public_id: uuid.UUID) -> HttpResponse:
    """The signed-in view of a split: take an open perek."""
    _require_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    dedication = get_object_or_404(Dedication, public_id=public_id, personal=True)
    context = _share_context(dedication)
    mine = set(
        LearningShare.objects.filter(
            dedication=dedication, taken_by_user=user
        ).values_list("unit_id", flat=True)
    )
    context.update(
        {
            "page_title": dedication.line(),
            "mine": mine,
            "share_url": request.build_absolute_uri(f"/d/{dedication.public_id}/"),
            "is_new": request.GET.get("new") == "1",
            "note": request.GET.get("note", ""),
            "first_name": user.first_name,
        }
    )
    return render_page(request, "web/dedications/manage.html", context)


@login_required
@require_POST
def take(request: HttpRequest, public_id: uuid.UUID) -> HttpResponse:
    _require_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    dedication = get_object_or_404(Dedication, public_id=public_id, personal=True)
    try:
        unit_id = int(request.POST.get("unit", ""))
    except ValueError:
        return redirect(f"/accounts/dedications/{public_id}/?note=bad")
    name = request.POST.get("name", "") or user.first_name or "A learner"
    taken = take_share(dedication, unit_id, user, name)
    return redirect(
        f"/accounts/dedications/{public_id}/?note={'taken' if taken else 'gone'}"
    )


# --- Sponsor a day, a perek or a sefer --------------------------------------------

SPONSOR_KINDS = [
    (Dedication.Kind.LEILUI_NISHMAT.value, "לעילוי נשמת"),
    (Dedication.Kind.REFUAH.value, "לרפואה שלמה"),
    (Dedication.Kind.ZECHUT.value, "לזכות"),
    (Dedication.Kind.SPONSOR.value, "Sponsored by"),
]
SPONSOR_SCOPES = [
    (Dedication.Scope.DAY.value, "A day of learning"),
    (Dedication.Scope.PEREK.value, "A perek"),
    (Dedication.Scope.SEFER.value, "A sefer"),
]


class SponsorForm(forms.Form):
    kind = forms.ChoiceField(choices=SPONSOR_KINDS)
    scope = forms.ChoiceField(choices=SPONSOR_SCOPES)
    book = forms.IntegerField(required=False)
    perek = forms.CharField(max_length=8, required=False)
    day = forms.DateField(required=False)
    honoree_name = forms.CharField(max_length=256, required=False)
    honoree_hebrew_name = forms.CharField(max_length=256, required=False)
    honorific = forms.ChoiceField(choices=list(HONORIFICS), required=False)
    dedicated_by = forms.CharField(max_length=256, required=False)

    def clean(self) -> dict[str, object] | None:
        data = super().clean() or {}
        if not (data.get("honoree_name") or data.get("honoree_hebrew_name")):
            raise forms.ValidationError("Write the name, in Hebrew or English.")
        scope = data.get("scope")
        if scope == Dedication.Scope.DAY and not data.get("day"):
            raise forms.ValidationError("Choose the day.")
        if scope in (Dedication.Scope.PEREK, Dedication.Scope.SEFER) and not data.get(
            "book"
        ):
            raise forms.ValidationError("Choose the sefer.")
        if scope == Dedication.Scope.PEREK and not data.get("perek"):
            raise forms.ValidationError("Choose the perek.")
        return data


def _sponsor_target(
    data: dict[str, object], books: Sequence[Book]
) -> tuple[Book | None, Unit | None, str]:
    scope = str(data["scope"])
    if scope == Dedication.Scope.DAY:
        return None, None, ""
    book = next((b for b in books if b.id == data.get("book")), None)
    if book is None:
        return None, None, "Choose a sefer from the list."
    if scope == Dedication.Scope.SEFER:
        return book, None, ""
    unit = Unit.objects.filter(book=book, slug=str(data.get("perek", ""))).first()
    if unit is None:
        return None, None, "That perek isn't in this sefer."
    return book, unit, ""


@login_required
@require_http_methods(["GET", "POST"])
def sponsor(request: HttpRequest) -> HttpResponse:
    """Ask to sponsor a day, a perek or a sefer: preview, then send the request."""
    _require_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    books = _books()
    form = SponsorForm(request.POST or None)
    preview: Context | None = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        book, unit, problem = _sponsor_target(data, books)
        day = data.get("day")
        if problem:
            form.add_error(None, problem)
        elif request.POST.get("action") != "save":
            preview = _preview(data, book)
            preview.update(
                {
                    "unit": unit,
                    "day": day,
                    "rest_day": isinstance(day, datetime.date) and is_rest(day),
                }
            )
        else:
            dedication = Dedication(
                personal=False,
                kind=str(data["kind"]),
                scope=str(data["scope"]),
                book=book if unit is None else unit.book,
                unit=unit,
                day=day if data["scope"] == Dedication.Scope.DAY else None,
                honoree_name=str(data["honoree_name"]),
                honoree_hebrew_name=str(data["honoree_hebrew_name"]),
                honorific=str(data["honorific"] or ""),
                dedicated_by=str(data["dedicated_by"]),
                status=Dedication.Approval.PENDING,
                created_by=user,
            )
            checkout = payment_provider().start(dedication)
            dedication.payment_ref = checkout.reference
            dedication.amount_dollars = checkout.amount_dollars
            dedication.payment = (
                Dedication.Payment.STARTED if checkout.url else Dedication.Payment.NONE
            )
            dedication.save()
            if checkout.url:
                return redirect(checkout.url)
            return redirect(f"/accounts/dedications/sponsor/?sent={checkout.reference}")
    return render_page(
        request,
        "web/dedications/sponsor.html",
        {
            "page_title": "Dedicate the learning",
            "form": form,
            "books": books,
            "kinds": SPONSOR_KINDS,
            "scopes": SPONSOR_SCOPES,
            "honorifics": HONORIFICS,
            "preview": preview,
            "sent": request.GET.get("sent", "")[:16],
            "prices": settings.DEDICATION_PRICES,
        },
    )
