"""Linking a WhatsApp number (POST endpoints of /accounts/reminders/).

1. `start`: the learner types a number; we send a 6-digit code to it by an
   approved template. The code is kept in the learner's own *signed* session
   value (number, code, time, tries), never in the database.
2. `verify`: they type the code; if it matches, the number is saved with the time
   it was verified (`whatsapp_opt_in_at`) and messages are switched on.
3. `update`: change the time, switch off, or remove the number.

All of it 404s while WHATSAPP_ENABLED is off. A number can belong to one
learner; a code is sent at most once a minute and tried five times.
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
    WhatsAppSender,
    default_whatsapp_sender,
    normalize_number,
)

from .learner import learner_settings
from .private import signed_in_user
from .reminders import time_choices

SESSION_KEY = "whatsapp_pending"
SALT = "whatsapp-code"
CODE_LIFETIME = datetime.timedelta(minutes=10)
RESEND_AFTER = datetime.timedelta(minutes=1)
MAX_TRIES = 5
MAX_CODES_A_DAY = 5


def _now() -> datetime.datetime:
    return timezone.now()


def _sender() -> WhatsAppSender:
    return default_whatsapp_sender()


def _back(flag: str) -> HttpResponse:
    return redirect(f"/accounts/reminders/?wa={flag}#whatsapp")


def _learner(request: HttpRequest) -> LearnerSettings:
    if not settings.WHATSAPP_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    return learner_settings(user)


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
        LearnerSettings.objects.filter(
            whatsapp_number=number, whatsapp_opt_in_at__isnull=False
        )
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
        channel=Channel.WHATSAPP,
        kind=OutboundMessage.Kind.TEST,
        created_at__gte=now - datetime.timedelta(days=1),
    ).count()
    if sent_today >= MAX_CODES_A_DAY:
        return _back("limit")
    code = f"{secrets.randbelow(1_000_000):06d}"
    message = OutboundMessage.objects.create(
        user=learner.user, channel=Channel.WHATSAPP, kind=OutboundMessage.Kind.TEST
    )
    try:
        provider_id = _sender().send_template(
            number, settings.WHATSAPP_CODE_TEMPLATE, (code,)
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
    learner.whatsapp_number = str(pending["number"])
    learner.whatsapp_opt_in_at = _now()
    learner.whatsapp_enabled = True
    learner.save(
        update_fields=["whatsapp_number", "whatsapp_opt_in_at", "whatsapp_enabled"]
    )
    return _back("linked")


@login_required
@require_POST
def update(request: HttpRequest) -> HttpResponse:
    learner = _learner(request)
    action = request.POST.get("action", "save")
    if action == "remove":
        learner.whatsapp_number = ""
        learner.whatsapp_opt_in_at = None
        learner.whatsapp_enabled = False
        learner.save(
            update_fields=["whatsapp_number", "whatsapp_opt_in_at", "whatsapp_enabled"]
        )
        return _back("removed")
    allowed = {value for value, _label in time_choices()}
    chosen = request.POST.get("time", "")
    if chosen in allowed:
        learner.whatsapp_time = datetime.time.fromisoformat(chosen)
    learner.whatsapp_enabled = bool(request.POST.get("enabled")) and bool(
        learner.whatsapp_number
    )
    learner.save(update_fields=["whatsapp_time", "whatsapp_enabled"])
    return _back("saved")
