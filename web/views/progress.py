"""Resume where you stopped, and mark a perek learned: the JSON endpoints the
study pages' script (web/static/web/js/progress.js) calls. All under /accounts/,
so never cached; see web/views/private.py."""

import datetime
from typing import Literal

from django.conf import settings
from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict, Field

from tssite.progress.api import (
    MAX_RECORDINGS_PER_REQUEST,
    Learned,
    Position,
    PostedTextPrefs,
    check_siyum_for_recording,
    interface_language,
    learned_for,
    mark_learned,
    positions_for,
    save_interface_language,
    save_position,
    save_text_prefs,
    saved_text_prefs,
    undo_learned,
)

from .private import bad_request, json_login_required, local_day, parse_body

# Twelve hours: longer than any class
MAX_SECONDS = 12 * 60 * 60


class PositionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recording: int = Field(ge=1)
    position: float = Field(ge=0, le=MAX_SECONDS)
    duration: float = Field(default=0, ge=0, le=MAX_SECONDS)
    # Seconds actually played since the last save (for the learning day)
    listened: float = Field(default=0, ge=0, le=MAX_SECONDS)
    day: datetime.date | None = None


class LearnedBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recording: int = Field(ge=1)
    day: datetime.date | None = None


def _position_json(position: Position) -> dict[str, object]:
    return {
        "position": position.position,
        "duration": position.duration,
        "resumable": position.resumable,
    }


def _learned_json(learned: Learned) -> dict[str, object]:
    return {
        "times": learned.times,
        "last": learned.last.date().isoformat() if learned.last else None,
    }


def _recording_ids(request: HttpRequest) -> list[int] | None:
    ids: list[int] = []
    for value in request.GET.get("recordings", "").split(","):
        if not value:
            continue
        if not value.isdigit():
            return None
        ids.append(int(value))
    return ids[:MAX_RECORDINGS_PER_REQUEST]


@require_GET
@json_login_required
def progress(request: HttpRequest, user: User) -> HttpResponse:
    """GET /accounts/progress/?recordings=1,2: where the learner stopped in each
    recording, and how many times they learned its perek."""
    ids = _recording_ids(request)
    if ids is None:
        return bad_request("recordings must be a comma-separated list of ids")
    positions = positions_for(user, ids)
    learned = learned_for(user, ids)
    return JsonResponse(
        {
            "positions": {str(k): _position_json(v) for k, v in positions.items()},
            "learned": {str(k): _learned_json(v) for k, v in learned.items()},
        }
    )


@require_POST
@json_login_required
def position(request: HttpRequest, user: User) -> HttpResponse:
    body = parse_body(request, PositionBody)
    if body is None:
        return bad_request()
    saved = save_position(
        user,
        body.recording,
        position=int(body.position),
        duration=int(body.duration),
        listened=round(body.listened),
        day=local_day(body.day, timezone.now()),
    )
    if saved is None:
        return JsonResponse({"error": "no such recording"}, status=404)
    return JsonResponse(_position_json(saved))


@require_POST
@json_login_required
def learned(request: HttpRequest, user: User) -> HttpResponse:
    body = parse_body(request, LearnedBody)
    if body is None:
        return bad_request()
    now = timezone.now()
    day = local_day(body.day, now)
    result = mark_learned(user, body.recording, day, now)
    if result is None:
        return JsonResponse({"error": "no such recording"}, status=404)
    data = _learned_json(result)
    # Spec 71: finishing a ספר is a siyum (off until SIYUM_ENABLED, D-21)
    if settings.SIYUM_ENABLED:
        siyum = check_siyum_for_recording(user, body.recording, day)
        if siyum is not None:
            data["siyum"] = {
                "url": f"/accounts/siyum/{siyum.pk}/",
                "title": siyum.book.title if siyum.book else "",
            }
    return JsonResponse(data)


@require_POST
@json_login_required
def learned_undo(request: HttpRequest, user: User) -> HttpResponse:
    body = parse_body(request, LearnedBody)
    if body is None:
        return bad_request()
    result = undo_learned(user, body.recording)
    if result is None:
        return JsonResponse({"error": "no such recording"}, status=404)
    return JsonResponse(_learned_json(result))


class PreferencesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: PostedTextPrefs | None = None
    ui_language: Literal["en", "he"] | None = None


def _preferences_json(user: User) -> dict[str, object]:
    saved = saved_text_prefs(user)
    return {
        "text": saved.model_dump() if saved else None,
        "ui_language": interface_language(user),
    }


@json_login_required
def preferences(request: HttpRequest, user: User) -> HttpResponse:
    """GET /accounts/preferences/ -> {"text": {...} or null, "ui_language": "en"|"he"};
    POST {"text": {...}} and/or {"ui_language": "he"} saves how the learner likes
    the text of a perek (spec 36) and the language of their own pages (spec 38)."""
    if request.method == "GET":
        return JsonResponse(_preferences_json(user))
    if request.method != "POST":
        return HttpResponseNotAllowed(["GET", "POST"])
    body = parse_body(request, PreferencesBody)
    if body is None or (body.text is None and body.ui_language is None):
        return bad_request()
    if body.text is not None:
        save_text_prefs(user, body.text)
    if body.ui_language is not None:
        save_interface_language(user, body.ui_language)
    return JsonResponse(_preferences_json(user))
