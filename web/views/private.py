"""Helpers for the private, per-learner part of the site under /accounts/.

Everything here is served only under /accounts/, which CloudFront never caches
and web.middleware.AccountsMiddleware marks no-store and noindex. The public
pages stay the same for every visitor; their scripts ask these endpoints for
anything personal, and get a 401 (or a 404 while sign-in is off) when nobody
is signed in.
"""

import datetime
import json
from collections.abc import Callable
from functools import wraps

from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET
from pydantic import BaseModel, ValidationError

type JsonView = Callable[[HttpRequest, User], HttpResponse]


def signed_in_user(request: HttpRequest) -> User | None:
    """The signed-in user, or None for a visitor."""
    user = request.user
    if isinstance(user, User) and user.is_active:
        return user
    return None


def json_login_required(view: JsonView) -> Callable[[HttpRequest], HttpResponse]:
    """Call `view` with the signed-in user; answer 401 JSON (not a redirect to
    the login page) for anyone else, since scripts, not people, call these."""

    @wraps(view)
    def wrapped(request: HttpRequest) -> HttpResponse:
        user = signed_in_user(request)
        if user is None:
            return JsonResponse({"error": "not signed in"}, status=401)
        return view(request, user)

    return wrapped


def parse_body[T: BaseModel](request: HttpRequest, model: type[T]) -> T | None:
    """The request's JSON body as `model`, or None if it is not valid."""
    try:
        return model.model_validate(json.loads(request.body or b"{}"))
    except (ValueError, ValidationError):
        return None


def bad_request(message: str = "invalid request") -> JsonResponse:
    return JsonResponse({"error": message}, status=400)


def local_day(claimed: datetime.date | None, now: datetime.datetime) -> datetime.date:
    """The learner's own date for a write.

    The browser sends its local date. Time zones are at most a day either side
    of UTC, so anything further from today's UTC date is not believed and the
    UTC date is used instead.
    """
    utc_today = now.astimezone(datetime.UTC).date()
    if claimed is not None and abs((claimed - utc_today).days) <= 1:
        return claimed
    return utc_today


@require_GET
def whoami(request: HttpRequest) -> HttpResponse:
    """Whether someone is signed in, and the CSRF token their scripts must send.

    The CSRF cookie is HttpOnly (no script reads it), so scripts get the token
    here, in a response that is never cached.
    """
    user = signed_in_user(request)
    if user is None:
        return JsonResponse({"signed_in": False}, status=401)
    return JsonResponse(
        {
            "signed_in": True,
            "name": user.get_full_name() or user.get_username(),
            "csrf": get_token(request),
        }
    )
