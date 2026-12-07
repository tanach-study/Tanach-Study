"""Follow a featured schedule: the JSON endpoints follow.js calls from the
public schedule pages. All under /accounts/, so never cached; see
web/views/private.py."""

import uuid

from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from tssite.schedules.api import follow, followed_ids, unfollow

from .private import signed_in_user


def _not_signed_in() -> JsonResponse:
    return JsonResponse({"error": "not signed in"}, status=401)


def _following(user: User) -> list[str]:
    return [str(i) for i in followed_ids(user)]


@require_POST
def follow_schedule(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    """POST /accounts/schedules/<id>/follow/"""
    user = signed_in_user(request)
    if user is None:
        return _not_signed_in()
    if follow(user, schedule_id) is None:
        return JsonResponse({"error": "no such schedule"}, status=404)
    return JsonResponse({"following": _following(user)})


@require_POST
def unfollow_schedule(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    """POST /accounts/schedules/<id>/unfollow/"""
    user = signed_in_user(request)
    if user is None:
        return _not_signed_in()
    unfollow(user, schedule_id)
    return JsonResponse({"following": _following(user)})


@require_GET
def following(request: HttpRequest) -> HttpResponse:
    """GET /accounts/schedules/following/: the featured schedules I follow."""
    user = signed_in_user(request)
    if user is None:
        return _not_signed_in()
    return JsonResponse({"following": _following(user)})
