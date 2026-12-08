"""The app and push reminders (spec 70), under /accounts/ (never cached).

POST /accounts/devices/          {"platform": "ios"|"android"|"web", "token": "..."}
                                 registers this phone or browser (idempotent)
POST /accounts/devices/remove/   {"token": "..."} stops pushes to it
GET  /accounts/push/latest/      what a browser shows when a Web Push arrives
                                 (Web Push is sent without a payload)

All 404 while PUSH_ENABLED is off (decision D-19).
"""

from typing import Literal

from django.conf import settings
from django.contrib.auth.models import User
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict, Field

from tssite.progress.api import Device
from tssite.reminders.api import latest_for, vapid_public_key

from .common import Context
from .private import bad_request, json_login_required, parse_body

MAX_DEVICES_PER_LEARNER = 20


class DeviceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: Literal["ios", "android", "web"]
    token: str = Field(min_length=8, max_length=4000)


class RemoveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=8, max_length=4000)


def _push_on() -> None:
    if not settings.PUSH_ENABLED:
        raise Http404


def push_context() -> Context:
    """What the reminders page needs to offer notifications (nothing while off)."""
    if not settings.PUSH_ENABLED:
        return {"push_enabled": False}
    key = settings.WEB_PUSH_VAPID_PRIVATE_KEY
    return {
        "push_enabled": True,
        "push_public_key": vapid_public_key(key) if key else "",
    }


@require_POST
@json_login_required
def register(request: HttpRequest, user: User) -> HttpResponse:
    _push_on()
    body = parse_body(request, DeviceBody)
    if body is None:
        return bad_request()
    device = Device.objects.filter(
        user=user, platform=body.platform, push_token=body.token
    ).first()
    if device is None:
        if Device.objects.filter(user=user).count() >= MAX_DEVICES_PER_LEARNER:
            # Drop the device not seen for longest to make room
            oldest = Device.objects.filter(user=user).order_by("last_seen_at").first()
            if oldest is not None:
                oldest.delete()
        device = Device.objects.create(
            user=user, platform=body.platform, push_token=body.token
        )
        status = 201
    else:
        device.enabled = True
        device.save(update_fields=["enabled", "last_seen_at"])
        status = 200
    return JsonResponse({"id": device.pk, "enabled": True}, status=status)


@require_POST
@json_login_required
def remove(request: HttpRequest, user: User) -> HttpResponse:
    _push_on()
    body = parse_body(request, RemoveBody)
    if body is None:
        return bad_request()
    count = Device.objects.filter(user=user, push_token=body.token).update(
        enabled=False
    )
    return JsonResponse({"removed": count})


@require_GET
@json_login_required
def latest(request: HttpRequest, user: User) -> HttpResponse:
    _push_on()
    message = latest_for(user, timezone.now())
    return JsonResponse(
        {"title": message.title, "body": message.body, "url": message.url}
    )
