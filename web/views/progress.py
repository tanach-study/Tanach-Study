"""Mark a perek learned: the JSON endpoints the study pages' script
(web/static/web/js/learned.js) calls. All under /accounts/, so never cached;
see web/views/private.py. Adapted from Jesse's PR #277."""

import datetime

from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict, Field

from tssite.progress.api import (
    MAX_RECORDINGS_PER_REQUEST,
    Learned,
    learned_for,
    mark_learned,
    undo_learned,
)

from .private import bad_request, json_login_required, local_day, parse_body


class LearnedBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recording: int = Field(ge=1)
    day: datetime.date | None = None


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
    """GET /accounts/progress/?recordings=1,2: how many times the learner
    learned the perek of each recording."""
    ids = _recording_ids(request)
    if ids is None:
        return bad_request("recordings must be a comma-separated list of ids")
    learned = learned_for(user, ids)
    return JsonResponse(
        {"learned": {str(k): _learned_json(v) for k, v in learned.items()}}
    )


@require_POST
@json_login_required
def learned(request: HttpRequest, user: User) -> HttpResponse:
    body = parse_body(request, LearnedBody)
    if body is None:
        return bad_request()
    now = timezone.now()
    result = mark_learned(user, body.recording, local_day(body.day, now), now)
    if result is None:
        return JsonResponse({"error": "no such recording"}, status=404)
    return JsonResponse(_learned_json(result))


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
