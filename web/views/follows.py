"""Follow a schedule: the JSON endpoints the schedules page's script
(web/static/web/js/follows.js) calls. All under /accounts/, so never cached;
see web/views/private.py."""

import uuid

from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict

from tssite.progress.api import followed_ids, set_following

from .private import bad_request, json_login_required, parse_body


class FollowBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schedule: uuid.UUID
    following: bool


@require_GET
@json_login_required
def following(request: HttpRequest, user: User) -> HttpResponse:
    """GET /accounts/schedules/following/: the ids of the schedules the learner
    follows."""
    return JsonResponse({"following": [str(i) for i in followed_ids(user)]})


@require_POST
@json_login_required
def follow(request: HttpRequest, user: User) -> HttpResponse:
    """POST /accounts/schedules/follow/ {schedule, following}: follow or unfollow."""
    body = parse_body(request, FollowBody)
    if body is None:
        return bad_request()
    result = set_following(user, body.schedule, body.following)
    if result is None:
        return JsonResponse({"error": "no such schedule"}, status=404)
    return JsonResponse({"schedule": str(body.schedule), "following": result})
