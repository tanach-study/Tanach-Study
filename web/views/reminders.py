"""The daily email: turn it on, pick the time (/accounts/reminders/), and
unsubscribe from a link in the email, signed in or not
(/accounts/reminders/unsubscribe/<token>/)."""

import datetime
import uuid

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from tssite.progress.api import LearnerSettings
from tssite.reminders.api import can_email
from tssite.schedules.api import valid_timezone

from .common import Context
from .learner import active_schedule, learner_settings, render_learner
from .private import signed_in_user


def _time_choices() -> list[tuple[str, str]]:
    choices = []
    for minutes in range(5 * 60, 22 * 60 + 1, 30):
        time = datetime.time(minutes // 60, minutes % 60)
        label = f"{(time.hour - 1) % 12 + 1}:{time.minute:02} {'AM' if time.hour < 12 else 'PM'}"
        choices.append((time.strftime("%H:%M"), label))
    return choices


class ReminderForm(forms.Form):
    enabled = forms.BooleanField(required=False)
    time = forms.ChoiceField(choices=_time_choices)
    timezone = forms.CharField(max_length=64, required=False)


@login_required
@require_http_methods(["GET", "POST"])
def reminder_settings(request: HttpRequest) -> HttpResponse:
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    learner = learner_settings(user)
    saved = False
    if request.method == "POST":
        form = ReminderForm(request.POST)
        if form.is_valid():
            learner.reminder_enabled = bool(form.cleaned_data["enabled"])
            learner.reminder_time = datetime.time.fromisoformat(
                str(form.cleaned_data["time"])
            )
            zone = str(form.cleaned_data["timezone"] or "")
            if zone and valid_timezone(zone):
                learner.timezone = zone
            learner.save(
                update_fields=["reminder_enabled", "reminder_time", "timezone"]
            )
            return redirect("/accounts/reminders/?saved=1")
    else:
        form = ReminderForm(
            initial={
                "enabled": learner.reminder_enabled,
                "time": learner.reminder_time.strftime("%H:%M"),
            }
        )
        saved = request.GET.get("saved") == "1"
    context: Context = {
        "page_title": "Daily email",
        "form": form,
        "learner": learner,
        "email": user.email,
        "can_email": can_email(user),
        "has_schedule": active_schedule(user) is not None,
        "times": _time_choices(),
        "selected_time": str(form["time"].value()),
        "enabled": bool(form["enabled"].value()),
        "saved": saved,
    }
    status = 400 if form.is_bound else 200
    return render_learner(
        request, "learner/reminders.html", context, "today", status=status
    )


@csrf_exempt
@require_http_methods(["GET", "POST"])
def unsubscribe(request: HttpRequest, token: uuid.UUID) -> HttpResponse:
    """GET asks first (mail scanners open links); POST turns reminders off.

    The POST needs no CSRF token: it is the one-click unsubscribe mail
    providers send (RFC 8058, the List-Unsubscribe-Post header), and all it
    can do is stop the email for whoever holds the link.
    """
    learner = (
        LearnerSettings.objects.filter(unsubscribe_token=token)
        .select_related("user")
        .first()
    )
    if learner is None:
        return render(
            request, "learner/unsubscribe.html", {"unknown": True}, status=404
        )
    if request.method == "POST":
        if learner.reminder_enabled:
            learner.reminder_enabled = False
            learner.save(update_fields=["reminder_enabled"])
        return render(request, "learner/unsubscribe.html", {"done": True})
    return render(
        request,
        "learner/unsubscribe.html",
        {"email": learner.user.email, "enabled": learner.reminder_enabled},
    )
