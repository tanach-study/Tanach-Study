"""The Telegram section of the reminders page (spec 75; off until D-40).

Connecting is a t.me deep link carrying a short signed token; the bot links the
chat that opens it (see `webhooks.telegram`). Here the learner picks a time,
pauses or disconnects."""

import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from tssite.progress.api import LearnerSettings
from tssite.reminders.api import link_url

from . import reminders as reminder_views  # (module, not names: it imports us)
from .common import Context
from .learner import learner_settings
from .private import signed_in_user

NOTES = {
    "saved": "Telegram settings saved.",
    "removed": "Telegram is disconnected. You can also delete the chat in Telegram.",
}


def telegram_context(request: HttpRequest, learner: LearnerSettings) -> Context:
    if not settings.TELEGRAM_ENABLED:
        return {"telegram_enabled": False}
    return {
        "telegram_enabled": True,
        "telegram_linked": bool(learner.telegram_chat_id),
        "telegram_on": learner.telegram_enabled,
        "telegram_link": link_url(learner.user_id),
        "telegram_note": NOTES.get(request.GET.get("telegram", ""), ""),
        "telegram_times": reminder_views.time_choices(),
        "telegram_selected_time": learner.telegram_time.strftime("%H:%M"),
    }


@login_required
@require_POST
def update(request: HttpRequest) -> HttpResponse:
    if not settings.TELEGRAM_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    learner = learner_settings(user)
    if request.POST.get("action") == "remove":
        learner.telegram_chat_id = ""
        learner.telegram_enabled = False
        learner.save(update_fields=["telegram_chat_id", "telegram_enabled"])
        return redirect("/accounts/reminders/?telegram=removed#telegram")
    allowed = {value for value, _label in reminder_views.time_choices()}
    chosen = request.POST.get("time", "")
    if chosen in allowed:
        learner.telegram_time = datetime.time.fromisoformat(chosen)
    learner.telegram_enabled = bool(request.POST.get("enabled")) and bool(
        learner.telegram_chat_id
    )
    learner.save(update_fields=["telegram_time", "telegram_enabled"])
    return redirect("/accounts/reminders/?telegram=saved#telegram")
