"""Linking a phone number for the daily SMS (spec 75), the way WhatsApp does it
(web/views/whatsapp.py): a 6-digit code by SMS kept in the learner's own signed
session value, then the number is saved with the time it was verified.

POST /accounts/reminders/sms/          send a code
POST /accounts/reminders/sms/verify/   check it; turns the texts on
POST /accounts/reminders/sms/settings/ time, on/off, or remove the number

All 404 while SMS_ENABLED is off (decision D-37).
"""

import datetime
import secrets

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from tssite.progress.api import LearnerSettings
from tssite.reminders.api import (
    Channel,
    OutboundMessage,
    SmsSender,
    default_sms_sender,
    normalize_number,
)

from . import reminders as reminder_views  # (module, not names: it imports us)
from .common import Context
from .learner import learner_settings
from .private import signed_in_user

SESSION_KEY = "sms_pending"
SALT = "sms-code"
CODE_LIFETIME = datetime.timedelta(minutes=10)
RESEND_AFTER = datetime.timedelta(minutes=1)
MAX_TRIES = 5
MAX_CODES_A_DAY = 5

NOTES = {
    "sent": "We texted you a 6-digit code. It works for 10 minutes.",
    "linked": "Your number is linked. Your first text comes on your next learning day.",
    "saved": "Text message settings saved.",
    "removed": "Your number was removed.",
    "badnumber": "That doesn't look like a phone number. Include the country code, like +1.",
    "taken": "That number is already linked to another account.",
    "wait": "Please wait a minute before asking for another code.",
    "limit": "Too many codes today. Please try again tomorrow.",
    "failed": "We couldn't send the code. Please try again in a few minutes.",
    "wrongcode": "That code isn't right. Check the message and try again.",
    "expired": "That code has expired. Ask for a new one.",
}


def _now() -> datetime.datetime:
    return timezone.now()


def _sender() -> SmsSender:
    return default_sms_sender()


def _back(flag: str) -> HttpResponse:
    return redirect(f"/accounts/reminders/?sms={flag}#sms")


def _learner(request: HttpRequest) -> LearnerSettings:
    if not settings.SMS_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    return learner_settings(user)


def sms_context(request: HttpRequest, learner: LearnerSettings) -> Context:
    if not settings.SMS_ENABLED:
        return {"sms_enabled": False}
    flag = request.GET.get("sms", "")
    return {
        "sms_enabled": True,
        "sms_linked": bool(learner.sms_opt_in_at and learner.sms_number),
        "sms_on": learner.sms_enabled,
        "sms_note": NOTES.get(flag, ""),
        "sms_code_sent": flag in ("sent", "wrongcode"),
        "sms_times": reminder_views.time_choices(),
        "sms_selected_time": learner.sms_time.strftime("%H:%M"),
        "sms_last4": learner.sms_number[-4:],
    }


def _pending(request: HttpRequest) -> dict[str, object] | None:
    raw = request.session.get(SESSION_KEY)
    if not isinstance(raw, str):
        return None
    try:
        value = signing.loads(
            raw, salt=SALT, max_age=int(CODE_LIFETIME.total_seconds())
        )
    except signing.BadSignature:
        return None
    return value if isinstance(value, dict) else None


def _store(request: HttpRequest, pending: dict[str, object]) -> None:
    request.session[SESSION_KEY] = signing.dumps(pending, salt=SALT)


@login_required
@require_POST
def start(request: HttpRequest) -> HttpResponse:
    learner = _learner(request)
    number = normalize_number(request.POST.get("number", ""))
    if number is None:
        return _back("badnumber")
    taken = (
        LearnerSettings.objects.filter(sms_number=number, sms_opt_in_at__isnull=False)
        .exclude(pk=learner.pk)
        .exists()
    )
    if taken:
        return _back("taken")
    now = _now()
    pending = _pending(request)
    if (
        pending is not None
        and now.timestamp() - float(str(pending["at"])) < RESEND_AFTER.total_seconds()
    ):
        return _back("wait")
    sent_today = OutboundMessage.objects.filter(
        user=learner.user,
        channel=Channel.SMS,
        kind=OutboundMessage.Kind.TEST,
        created_at__gte=now - datetime.timedelta(days=1),
    ).count()
    if sent_today >= MAX_CODES_A_DAY:
        return _back("limit")
    code = f"{secrets.randbelow(1_000_000):06d}"
    message = OutboundMessage.objects.create(
        user=learner.user, channel=Channel.SMS, kind=OutboundMessage.Kind.TEST
    )
    try:
        provider_id = _sender().send_text(
            number, f"Your Tanach Study code is {code}. It works for 10 minutes."
        )
    except Exception as error:
        OutboundMessage.objects.filter(pk=message.pk).update(
            status=OutboundMessage.Status.FAILED, error=str(error)[:500]
        )
        return _back("failed")
    OutboundMessage.objects.filter(pk=message.pk).update(
        status=OutboundMessage.Status.SENT, provider_id=provider_id
    )
    _store(request, {"number": number, "code": code, "at": now.timestamp(), "tries": 0})
    return _back("sent")


@login_required
@require_POST
def verify(request: HttpRequest) -> HttpResponse:
    learner = _learner(request)
    pending = _pending(request)
    if pending is None:
        return _back("expired")
    tries = int(str(pending["tries"]))
    if tries >= MAX_TRIES:
        request.session.pop(SESSION_KEY, None)
        return _back("expired")
    entered = request.POST.get("code", "").strip().replace(" ", "")
    if not secrets.compare_digest(entered.encode(), str(pending["code"]).encode()):
        pending["tries"] = tries + 1
        _store(request, pending)
        return _back("wrongcode")
    request.session.pop(SESSION_KEY, None)
    learner.sms_number = str(pending["number"])
    learner.sms_opt_in_at = _now()
    learner.sms_enabled = True
    learner.save(update_fields=["sms_number", "sms_opt_in_at", "sms_enabled"])
    return _back("linked")


@login_required
@require_POST
def update(request: HttpRequest) -> HttpResponse:
    learner = _learner(request)
    if request.POST.get("action") == "remove":
        learner.sms_number = ""
        learner.sms_opt_in_at = None
        learner.sms_enabled = False
        learner.save(update_fields=["sms_number", "sms_opt_in_at", "sms_enabled"])
        return _back("removed")
    allowed = {value for value, _label in reminder_views.time_choices()}
    chosen = request.POST.get("time", "")
    if chosen in allowed:
        learner.sms_time = datetime.time.fromisoformat(chosen)
    learner.sms_enabled = bool(request.POST.get("enabled")) and bool(learner.sms_number)
    learner.save(update_fields=["sms_time", "sms_enabled"])
    return _back("saved")
