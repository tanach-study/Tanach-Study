"""Mishna in a year (/accounts/mishna-year/): a learner starts, changes or stops
their own plan to learn the whole Mishna (tssite/schedules/mishna_year.py).

The form takes a start date, the daily amount (the one that ends in a year, or
the learner's own), the calendar, and whether to pause on Shabbat and holidays.
"Preview" shows the amount and the end date without saving; "Start" saves. Under
/accounts/, so never cached.
"""

import datetime
from dataclasses import dataclass

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, QueryDict
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from tssite.schedules.api import (
    DEFAULT_SKIP,
    MISHNA_MAX_PER_DAY,
    MishnaDay,
    MishnaYear,
    SkipRules,
    all_mishnayot,
    mishna_end_date,
    mishna_plan,
    mishna_year_pace,
    schedule_today,
)

from .common import Context
from .marketing import chrome

# The longest a start date may be from today, either way
MAX_START_OFFSET = datetime.timedelta(days=366)


@dataclass(frozen=True)
class Choice:
    start: datetime.date
    # None: the amount that ends in a year
    per_day: int | None
    calendar: str
    pause: bool

    @property
    def rules(self) -> SkipRules:
        return SkipRules(
            calendar="israel" if self.calendar == "israel" else "diaspora",
            skip=frozenset(DEFAULT_SKIP if self.pause else ()),
        )

    @property
    def amount(self) -> int:
        return self.per_day or mishna_year_pace(self.start, self.rules)


def plan_today(plan: MishnaYear, day: datetime.date) -> MishnaDay:
    return mishna_plan(day, plan.start_date, plan.daily_amount, plan.skip_rules)


def summary(choice: Choice) -> Context:
    amount = choice.amount
    end = mishna_end_date(choice.start, amount, choice.rules)
    return {
        "amount": amount,
        "end": f"{end:%A, %B} {end.day}, {end.year}",
        "total": len(all_mishnayot()),
    }


def _choice_of(plan: MishnaYear) -> Choice:
    return Choice(
        plan.start_date,
        plan.per_day,
        plan.calendar,
        bool(plan.skip_days),
    )


def _parse(data: QueryDict, today: datetime.date) -> tuple[Choice | None, str]:
    """The form's choice, or None and what is wrong with it."""
    try:
        start = datetime.date.fromisoformat(data.get("start", ""))
    except ValueError:
        return None, "Choose a start date."
    if abs(start - today) > MAX_START_OFFSET:
        return None, "Choose a start date within a year of today."
    per_day: int | None = None
    if data.get("pace") == "own":
        raw = data.get("per_day", "")
        if not raw.isdigit() or not 1 <= int(raw) <= MISHNA_MAX_PER_DAY:
            return None, f"Choose 1 to {MISHNA_MAX_PER_DAY} mishnayot a day."
        per_day = int(raw)
    calendar = "israel" if data.get("calendar") == "israel" else "diaspora"
    return Choice(start, per_day, calendar, data.get("pause") == "on"), ""


@login_required
@require_http_methods(["GET", "POST"])
def mishna_year(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not isinstance(user, User):
        raise PermissionDenied
    today = schedule_today()
    plan = MishnaYear.objects.filter(user=user).first()
    error = ""
    preview: Context | None = None
    choice = _choice_of(plan) if plan else Choice(today, None, "diaspora", pause=True)

    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "stop":
            MishnaYear.objects.filter(user=user).delete()
            return redirect("account_mishna_year")
        parsed, error = _parse(request.POST, today)
        if parsed is not None:
            choice = parsed
            if action == "save":
                MishnaYear.objects.update_or_create(
                    user=user,
                    defaults={
                        "start_date": parsed.start,
                        "per_day": parsed.per_day,
                        "calendar": parsed.calendar,
                        "skip_days": ",".join(DEFAULT_SKIP) if parsed.pause else "",
                    },
                )
                return redirect("account_today")
            preview = summary(parsed)

    context: Context = chrome(request)
    context.update(
        {
            "page_title": "Mishna in a year — Tanach Study",
            "plan": plan,
            "current": summary(_choice_of(plan)) if plan else None,
            "plan_today": plan_today(plan, today) if plan else None,
            "choice": {
                "start": choice.start.isoformat(),
                "own": choice.per_day is not None,
                "per_day": choice.per_day or choice.amount,
                "calendar": choice.calendar,
                "pause": choice.pause,
            },
            "preview": preview,
            "error": error,
            "max_per_day": MISHNA_MAX_PER_DAY,
        }
    )
    return render(
        request, "accounts/mishna_year.html", context, status=400 if error else 200
    )
