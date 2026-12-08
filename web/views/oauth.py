"""OAuth for the connector's personal tools (spec 76), on django-oauth-toolkit.

- /.well-known/oauth-authorization-server and /.well-known/oauth-protected-resource
  (RFC 8414, RFC 9728): how ChatGPT and Claude find the endpoints below.
- POST /o/register/ (RFC 7591): an AI app registers itself (open, rate limited,
  authorization code + https redirect URIs only).
- /accounts/oauth/authorize/: the consent screen. Under /accounts/ so it is on
  the sign-in host with the session, and never cached (AccountsMiddleware).
- POST /o/token/ and /o/revoke_token/.
- /accounts/connections/: the learner sees the apps they connected and
  disconnects them.

Every one of these is a 404 while CONNECTOR_OAUTH_ENABLED is off (D-23), and
none is ever cached (CloudFront needs no-cache behaviours for /o/* and
/.well-known/oauth-*, D-13).
"""

import json
from functools import wraps
from typing import Protocol

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from oauth2_provider import views as dot

from tssite.ask.api import RateLimited, check_rate, visitor_key
from tssite.connector.api import (
    connections_for,
    disconnect,
    oauth_enabled,
    registration_problem,
)

from .ask import client_address
from .common import Context
from .learner import render_learner
from .private import signed_in_user


class View(Protocol):
    def __call__(
        self, request: HttpRequest, /, *args: object, **kwargs: object
    ) -> HttpResponse: ...


def gated(view: View) -> View:
    """A 404 while the personal connector is off; never cached when on."""

    @wraps(view)
    def wrapped(
        request: HttpRequest, /, *args: object, **kwargs: object
    ) -> HttpResponse:
        if not oauth_enabled():
            raise Http404
        response = view(request, *args, **kwargs)
        response["Cache-Control"] = "no-store, private"
        return response

    return wrapped


_server_metadata: View = dot.OAuthServerMetadataView.as_view()
_resource_metadata: View = dot.OAuthProtectedResourceMetadataView.as_view()
_register: View = dot.DynamicClientRegistrationView.as_view()
_register_manage: View = dot.DynamicClientRegistrationManagementView.as_view()
_authorize: View = dot.AuthorizationView.as_view()
_token: View = dot.TokenView.as_view()
_revoke: View = dot.RevokeTokenView.as_view()

server_metadata = gated(_server_metadata)
resource_metadata = gated(_resource_metadata)
register_manage = gated(_register_manage)
authorize = gated(_authorize)
token = gated(_token)
revoke_token = gated(_revoke)


def _registration_error(text: str, status: int = 400) -> JsonResponse:
    return JsonResponse(
        {"error": "invalid_client_metadata", "error_description": text}, status=status
    )


@csrf_exempt
def register(request: HttpRequest) -> HttpResponse:
    """RFC 7591, narrowed: anyone may register (ChatGPT and Claude register
    themselves), but only for the authorization-code flow with https redirect
    URIs, CONNECTOR_REGISTER_PER_HOUR times an hour per visitor."""
    if not oauth_enabled():
        raise Http404
    response = _checked_register(request)
    response["Cache-Control"] = "no-store, private"
    return response


def _checked_register(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        return HttpResponse(status=405)
    try:
        check_rate(
            "oauth-register:" + visitor_key(client_address(request)),
            timezone.now(),
            settings.CONNECTOR_REGISTER_PER_HOUR,
        )
    except RateLimited:
        return _registration_error("too many registrations; try again later", 429)
    try:
        metadata = json.loads(request.body or b"{}")
    except ValueError:
        return _registration_error("the body must be JSON")
    if not isinstance(metadata, dict):
        return _registration_error("the body must be a JSON object")
    problem = registration_problem(metadata)
    if problem:
        return _registration_error(problem)
    return _register(request)


@never_cache
@require_http_methods(["GET", "POST"])
def connections(request: HttpRequest) -> HttpResponse:
    """/accounts/connections/: the AI apps connected to this account."""
    if not oauth_enabled():
        raise Http404
    user = signed_in_user(request)
    if user is None:
        return redirect_to_login(request.get_full_path())
    if request.method == "POST":
        try:
            app_id = int(request.POST.get("application", ""))
        except ValueError:
            return HttpResponse("Choose an app to disconnect.", status=400)
        disconnect(user, app_id)
        return redirect("/accounts/connections/?removed=1")
    context: Context = {
        "page_title": "Connected apps",
        "connections": connections_for(user, timezone.now()),
        "scope_text": settings.CONNECTOR_SCOPES,
        "removed": request.GET.get("removed") == "1",
        "mcp_url": f"{settings.CONNECTOR_SITE_URL}/mcp/me",
    }
    return render_learner(request, "learner/connections.html", context, "me")
