"""'Your year in Tanach' (spec 80, S28): /accounts/year/<hebrew year>/ and its
share card, /accounts/year/<hebrew year>/card.svg. Private (under /accounts/,
never cached); the card has numbers only, no name. 404 while
YEAR_IN_TANACH_ENABLED is off."""

import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_GET

from tssite.progress.api import YearRecap, recap_ready_on, year_recap
from tssite.schedules.api import hebrew_year

from .common import Context
from .learner import render_learner
from .private import signed_in_user

FIRST_YEAR = 5780


def _now() -> datetime.datetime:
    return timezone.now()


def _recap(request: HttpRequest, year: int) -> YearRecap:
    if not settings.YEAR_IN_TANACH_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    if not FIRST_YEAR <= year <= hebrew_year(timezone.localdate(_now())):
        raise Http404
    return year_recap(user, year)


@login_required
@require_GET
def year_page(request: HttpRequest, year: int) -> HttpResponse:
    recap = _recap(request, year)
    current = hebrew_year(timezone.localdate(_now()))
    context: Context = {
        "page_title": f"Your year in Tanach, {recap.label}",
        "recap": recap,
        "hours": recap.minutes // 60,
        "rest_minutes": recap.minutes % 60,
        "top_books": recap.books[:5],
        "in_progress": year == current,
        "ready_on": recap_ready_on(year),
        "previous": year - 1 if year - 1 >= FIRST_YEAR else None,
        "next": year + 1 if year + 1 <= current else None,
    }
    return render_learner(request, "learner/year.html", context, "me")


@login_required
@require_GET
def year_card(request: HttpRequest, year: int) -> HttpResponse:
    recap = _recap(request, year)
    svg = render_to_string(
        "learner/year_card.svg",
        {"recap": recap, "hours": recap.minutes // 60, "top": recap.books[:3]},
    )
    response = HttpResponse(svg, content_type="image/svg+xml; charset=utf-8")
    response["Content-Disposition"] = (
        f'inline; filename="tanach-study-year-{recap.hebrew_year}.svg"'
    )
    return response
