"""Siyum certificates and weekly goals (spec 71), under /accounts/ (never cached).

GET  /accounts/siyum/          the learner's siyumim
GET  /accounts/siyum/<id>/     the celebration and a print-friendly certificate
POST /accounts/siyum/<id>/     the name on it and the wording (Sephardic first)
POST /accounts/goals/          set or clear the weekly goal; back to My learning

All 404 while SIYUM_ENABLED / WEEKLY_GOALS_ENABLED are off (decision D-21).
"""

import datetime

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from tssite.library.api import SEFER_NAMES, hebrew_book_name
from tssite.progress.api import (
    Siyum,
    clear_goal,
    save_certificate,
    save_goal,
    siyum_of,
    siyumim_for,
)
from tssite.schedules.api import hebrew_date

from .common import Context
from .learner import long_day, render_learner
from .private import signed_in_user

# The wordings a learner can choose, Sephardic first
FORMULAS: tuple[tuple[str, str, str], ...] = (
    ("tizku", "תזכו למצוות", "May you merit more mitzvot"),
    ("yasher", "יישר כחכם", "Yasher koach"),
)


def _siyum_on() -> None:
    if not settings.SIYUM_ENABLED:
        raise Http404


def _hebrew_title(siyum: Siyum) -> str:
    if siyum.book is None:
        return ""
    return hebrew_book_name(siyum.book.slug) or SEFER_NAMES.get(siyum.book.slug, "")


def _english_title(siyum: Siyum) -> str:
    if siyum.book is None:
        return ""
    return siyum.book.title or siyum.book.slug.replace("-", " ").title()


def siyum_context(siyum: Siyum) -> Context:
    formula = next((f for f in FORMULAS if f[0] == siyum.formula), FORMULAS[0])
    day: datetime.date = siyum.completed_on
    return {
        "id": siyum.pk,
        "url": f"/accounts/siyum/{siyum.pk}/",
        "hebrew": _hebrew_title(siyum),
        "english": _english_title(siyum),
        "name": siyum.certificate_name,
        "formula": formula[0],
        "formula_he": formula[1],
        "formula_en": formula[2],
        # Hebrew date first
        "hebrew_date": hebrew_date(day),
        "date": long_day(day),
    }


class CertificateForm(forms.Form):
    name = forms.CharField(max_length=120, required=False)
    formula = forms.ChoiceField(choices=[(key, he) for key, he, _ in FORMULAS])


@login_required
@require_GET
def siyum_list(request: HttpRequest) -> HttpResponse:
    _siyum_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    context: Context = {
        "page_title": "Your siyumim",
        "siyumim": [siyum_context(s) for s in siyumim_for(user)],
    }
    return render_learner(request, "accounts/siyumim.html", context, "me")


@login_required
@require_http_methods(["GET", "POST"])
def certificate(request: HttpRequest, siyum_id: int) -> HttpResponse:
    _siyum_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    siyum = siyum_of(user, siyum_id)
    if siyum is None:
        raise Http404
    if request.method == "POST":
        form = CertificateForm(request.POST)
        if form.is_valid():
            save_certificate(
                siyum, form.cleaned_data["name"], form.cleaned_data["formula"]
            )
            return redirect(f"/accounts/siyum/{siyum.pk}/")
    if not siyum.certificate_name:
        siyum.certificate_name = user.get_full_name()
    context: Context = {
        "page_title": "Mazal tov",
        "siyum": siyum_context(siyum),
        "formulas": [{"key": k, "he": he, "en": en} for k, he, en in FORMULAS],
        "donate_url": "/donate/",
    }
    return render_learner(request, "accounts/siyum.html", context, "me")


@login_required
@require_POST
def goals(request: HttpRequest) -> HttpResponse:
    """Set (perakim, optional minutes) or clear (`clear=1`) the weekly goal."""
    if not settings.WEEKLY_GOALS_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    if request.POST.get("clear"):
        clear_goal(user)
        return redirect("/accounts/me/")
    try:
        perakim = int(request.POST.get("perakim", ""))
        minutes_text = request.POST.get("minutes", "").strip()
        minutes = int(minutes_text) if minutes_text else None
        save_goal(user, perakim, minutes)
    except ValueError:
        return redirect("/accounts/me/?goal=invalid")
    return redirect("/accounts/me/")
