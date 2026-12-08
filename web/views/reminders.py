"""The daily email: turn it on, pick the time (/accounts/reminders/), and
unsubscribe from a link in the email, signed in or not
(/accounts/reminders/unsubscribe/<token>/)."""

import datetime
import uuid

from django import forms
from django.conf import settings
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
from .devices import push_context
from .learner import active_schedule, learner_settings, render_learner
from .private import signed_in_user
from .sms import sms_context
from .telegram import telegram_context


def time_choices() -> list[tuple[str, str]]:
    choices = []
    for minutes in range(5 * 60, 22 * 60 + 1, 30):
        time = datetime.time(minutes // 60, minutes % 60)
        label = f"{(time.hour - 1) % 12 + 1}:{time.minute:02} {'AM' if time.hour < 12 else 'PM'}"
        choices.append((time.strftime("%H:%M"), label))
    return choices


class ReminderForm(forms.Form):
    enabled = forms.BooleanField(required=False)
    weekly = forms.BooleanField(required=False)
    friday = forms.BooleanField(required=False)
    time = forms.ChoiceField(choices=time_choices)
    timezone = forms.CharField(max_length=64, required=False)


# The ?list= of an unsubscribe link, and the setting it turns off
LISTS = {
    "weekly": "weekly_email_enabled",
    "friday": "friday_packet_enabled",
}

WHATSAPP_NOTES = {
    "sent": "We sent a 6-digit code to your WhatsApp. It works for 10 minutes.",
    "linked": "Your number is linked. Your first message comes on your next learning day.",
    "saved": "WhatsApp settings saved.",
    "removed": "Your number was removed.",
    "badnumber": "That doesn't look like a phone number. Include the country code, like +972 or +1.",
    "taken": "That number is already linked to another account.",
    "wait": "Please wait a minute before asking for another code.",
    "limit": "Too many codes today. Please try again tomorrow.",
    "failed": "We couldn't send the code. Please try again in a few minutes.",
    "wrongcode": "That code isn't right. Check the message and try again.",
    "expired": "That code has expired. Ask for a new one.",
}


def whatsapp_context(request: HttpRequest, learner: LearnerSettings) -> Context:
    """What the WhatsApp section needs: the group link (always, when set), and the
    personal-message form only while WHATSAPP_ENABLED is on."""
    flag = request.GET.get("wa", "")
    return {
        "whatsapp_group_url": settings.WHATSAPP_GROUP_URL,
        "whatsapp_enabled": settings.WHATSAPP_ENABLED,
        "whatsapp_linked": bool(learner.whatsapp_opt_in_at and learner.whatsapp_number),
        "whatsapp_note": WHATSAPP_NOTES.get(flag, ""),
        "whatsapp_code_sent": flag in ("sent", "wrongcode"),
        "whatsapp_times": time_choices(),
        "whatsapp_selected_time": learner.whatsapp_time.strftime("%H:%M"),
        "whatsapp_last4": learner.whatsapp_number[-4:],
    }


def friday_packet_offered() -> bool:
    """Whether the settings page offers the Friday packet (N2): it is off, and
    the page does not mention it, until the packet and the print center are on."""
    return settings.FRIDAY_PACKET_ENABLED and settings.PRINT_CENTER_ENABLED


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
            learner.weekly_email_enabled = bool(form.cleaned_data["weekly"])
            fields = [
                "reminder_enabled",
                "reminder_time",
                "timezone",
                "weekly_email_enabled",
            ]
            if friday_packet_offered():
                # Left alone while the packet is off, so a save here cannot undo a choice
                learner.friday_packet_enabled = bool(form.cleaned_data["friday"])
                fields.append("friday_packet_enabled")
            learner.save(update_fields=fields)
            return redirect("/accounts/reminders/?saved=1")
    else:
        form = ReminderForm(
            initial={
                "enabled": learner.reminder_enabled,
                "weekly": learner.weekly_email_enabled,
                "friday": learner.friday_packet_enabled,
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
        "times": time_choices(),
        "selected_time": str(form["time"].value()),
        "enabled": bool(form["enabled"].value()),
        "weekly": bool(form["weekly"].value()),
        "friday_offered": friday_packet_offered(),
        "friday": bool(form["friday"].value()),
        "saved": saved,
        **whatsapp_context(request, learner),
        **push_context(),
        **sms_context(request, learner),
        **telegram_context(request, learner),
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
    # The weekly email's link carries ?list=weekly and stops only that email; the
    # Friday packet's carries ?list=friday
    which = request.GET.get("list", "")
    field = LISTS.get(which, "reminder_enabled")
    weekly = which == "weekly"
    friday = which == "friday"
    name = "Friday packet" if friday else "weekly" if weekly else "daily"
    on = bool(getattr(learner, field))
    if request.method == "POST":
        if on:
            setattr(learner, field, False)
            learner.save(update_fields=[field])
        return render(
            request,
            "learner/unsubscribe.html",
            {"done": True, "weekly": weekly, "friday": friday, "list_name": name},
        )
    return render(
        request,
        "learner/unsubscribe.html",
        {
            "email": learner.user.email,
            "enabled": on,
            "weekly": weekly,
            "friday": friday,
            "list_name": name,
        },
    )
