"""Inbound webhooks. Not cached, not signed in: each one proves itself.

/hooks/whatsapp/ is the WhatsApp Cloud API's callback. Meta calls GET once to
verify it (hub.verify_token must match WHATSAPP_VERIFY_TOKEN) and POSTs every
reply and delivery receipt, signed with the app secret (X-Hub-Signature-256).
It answers 404 while WHATSAPP_ENABLED is off, and 403 for a bad signature.

Infra: CloudFront must forward /hooks/* to the origin with POST, no caching and
the X-Hub-Signature-256 header (decision D-13).
"""

import datetime
import json
import logging

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from tssite.progress.api import LearnerSettings
from tssite.reminders.api import (
    Channel,
    InboundMessage,
    WhatsAppSender,
    apply_status,
    default_sms_sender,
    default_whatsapp_sender,
    handle_message,
    handle_text,
    hash_number,
    normalize_number,
    parse_webhook,
    signature_ok,
    twilio_signature_ok,
)

logger = logging.getLogger(__name__)


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock for this page only)."""
    return timezone.now()


def _sender() -> WhatsAppSender:
    """The sender replies go out through (tests replace it)."""
    return default_whatsapp_sender()


@csrf_exempt
@never_cache
@require_http_methods(["GET", "POST"])
def whatsapp(request: HttpRequest) -> HttpResponse:
    if not settings.WHATSAPP_ENABLED:
        raise Http404
    if request.method == "GET":
        token = settings.WHATSAPP_VERIFY_TOKEN
        if (
            token
            and request.GET.get("hub.mode") == "subscribe"
            and request.GET.get("hub.verify_token") == token
        ):
            return HttpResponse(request.GET.get("hub.challenge", ""), status=200)
        return HttpResponse("forbidden", status=403)
    body = request.body
    if not signature_ok(body, request.headers.get("X-Hub-Signature-256", "")):
        return HttpResponse("bad signature", status=403)
    try:
        payload: object = json.loads(body)
    except ValueError:
        return HttpResponse("bad json", status=400)
    incoming, statuses = parse_webhook(payload)
    for update in statuses:
        apply_status(update.provider_id, update.status)
    if incoming:
        now = _now()
        sender = _sender()
        for message in incoming:
            try:
                handle_message(message.number, message.body, now, sender)
            except Exception:
                # Answer 200 anyway: Meta retries a failure for days, and the
                # message is already stored
                logger.exception("WhatsApp reply failed")
    return HttpResponse("ok")


def _sms_send(to: str, text: str) -> str:
    """How SMS replies leave (tests replace it)."""
    return default_sms_sender().send_text(to, text)


@csrf_exempt
@never_cache
@require_http_methods(["POST"])
def sms(request: HttpRequest) -> HttpResponse:
    """POST /hooks/sms/: Twilio's inbound SMS callback (spec 75), signed with the
    auth token (X-Twilio-Signature over SMS_WEBHOOK_URL and the form). A 404 while
    SMS_ENABLED is off. Replies go out through the API, so the answer is an empty
    TwiML document.

    Infra: CloudFront must forward /hooks/* with POST, no caching and the
    X-Twilio-Signature header (D-13)."""
    if not settings.SMS_ENABLED:
        raise Http404
    params = {key: request.POST.get(key, "") for key in request.POST}
    if not twilio_signature_ok(
        settings.SMS_WEBHOOK_URL, params, request.headers.get("X-Twilio-Signature", "")
    ):
        return HttpResponse("bad signature", status=403)
    number = normalize_number(params.get("From", ""))
    body = params.get("Body", "")
    empty = HttpResponse(
        '<?xml version="1.0" encoding="UTF-8"?><Response></Response>',
        content_type="text/xml",
    )
    if number is None:
        return empty
    learner = (
        LearnerSettings.objects.filter(
            sms_number=number, sms_opt_in_at__isnull=False, user__is_active=True
        )
        .select_related("user")
        .first()
    )
    if learner is None:
        # A stranger: keep only a salted hash of the number, never the text
        InboundMessage.objects.create(
            channel=Channel.SMS,
            from_number_hash=hash_number(number),
            parsed_intent=InboundMessage.Intent.UNKNOWN,
            handled_at=_now(),
        )
        return empty
    try:
        handle_text(Channel.SMS, learner, body, _now(), _sms_send)
    except Exception:
        logger.exception("SMS reply failed")
    return empty
