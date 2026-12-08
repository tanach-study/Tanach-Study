"""POST /mcp: the Tanach Study connector's MCP endpoint (spec 53).

Streamable HTTP, stateless: one JSON-RPC message per POST, one JSON answer
(202 with no body for a notification). GET answers 405 (we offer no event
stream). Never cached (CloudFront needs a no-cache behaviour for /mcp that
allows POST, D-13). No cookies are read; the read-only tools need no sign-in.
The Origin header, when a browser sends one, must be ours or listed in
CONNECTOR_ALLOWED_ORIGINS (the MCP spec's guard against DNS rebinding). Each
visitor gets CONNECTOR_RATE_LIMIT_PER_HOUR calls. A 404 while CONNECTOR_ENABLED
is off (D-23).
"""

import json

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from tssite.ask.api import RateLimited, check_rate, visitor_key
from tssite.connector.api import (
    ANONYMOUS,
    Caller,
    enabled,
    grant_for,
    handle,
    oauth_enabled,
    personal_tools,
)

from .ask import client_address
from .common import render_page


def _headers(response: HttpResponse) -> HttpResponse:
    response["Cache-Control"] = "no-store, private"
    response["X-Robots-Tag"] = "noindex"
    return response


def _origin_ok(request: HttpRequest) -> bool:
    origin = request.headers.get("Origin")
    if not origin:
        return True
    host = request.get_host()
    allowed = {f"https://{host}", f"http://{host}", *settings.CONNECTOR_ALLOWED_ORIGINS}
    return origin in allowed


def _challenge(request: HttpRequest, error: str = "") -> HttpResponse:
    """401 with the RFC 9728 pointer MCP clients follow to start OAuth."""
    metadata = request.build_absolute_uri(
        "/.well-known/oauth-protected-resource" + request.path.rstrip("/")
    )
    value = f'Bearer resource_metadata="{metadata}"'
    if error:
        value = f'Bearer error="{error}", resource_metadata="{metadata}"'
    response = JsonResponse({"error": error or "sign-in required"}, status=401)
    response["WWW-Authenticate"] = value
    return response


def caller_for(
    request: HttpRequest, *, required: bool = False
) -> Caller | HttpResponse:
    """Who is calling (spec 76). With CONNECTOR_OAUTH_ENABLED on, a valid Bearer
    token adds the personal tools its scopes allow; a bad or expired one is a
    401 so the client refreshes or signs in again. At /mcp/me (`required`) a
    missing token is a 401 too, which is how ChatGPT and Claude learn to start
    OAuth. With it off, tokens are ignored and everyone is anonymous."""
    if not oauth_enabled():
        return ANONYMOUS
    header = request.headers.get("Authorization", "")
    if not header:
        return _challenge(request) if required else ANONYMOUS
    scheme, _, raw = header.partition(" ")
    if scheme.lower() != "bearer" or not raw.strip():
        return _challenge(request, "invalid_request")
    resource = f"{settings.CONNECTOR_SITE_URL}{request.path.rstrip('/')}"
    grant = grant_for(raw.strip(), resource, timezone.now())
    if grant is None:
        return _challenge(request, "invalid_token")
    return Caller(extra_tools=personal_tools(grant.user, grant.scopes))


@csrf_exempt
def endpoint(request: HttpRequest) -> HttpResponse:
    return _serve(request, required=False)


@csrf_exempt
def personal_endpoint(request: HttpRequest) -> HttpResponse:
    """/mcp/me: the same server, but a learner's token is required (spec 76)."""
    if not oauth_enabled():
        raise Http404
    return _serve(request, required=True)


def _serve(request: HttpRequest, *, required: bool) -> HttpResponse:
    if not enabled():
        raise Http404
    if request.method != "POST":
        response = HttpResponse(status=405)
        response["Allow"] = "POST"
        return _headers(response)
    if not _origin_ok(request):
        return _headers(JsonResponse({"error": "origin not allowed"}, status=403))
    try:
        check_rate(
            "mcp:" + visitor_key(client_address(request)),
            timezone.now(),
            settings.CONNECTOR_RATE_LIMIT_PER_HOUR,
        )
    except RateLimited:
        return _headers(JsonResponse({"error": "rate limited"}, status=429))
    caller = caller_for(request, required=required)
    if isinstance(caller, HttpResponse):
        return _headers(caller)
    answer = handle(request.body, caller)
    if answer is None:
        return _headers(HttpResponse(status=202))
    return _headers(
        HttpResponse(
            json.dumps(answer, ensure_ascii=False), content_type="application/json"
        )
    )


def connector_page(request: HttpRequest) -> HttpResponse:
    """/connector/: what the connector is, how to add it, what it keeps (spec 54)."""
    if not enabled():
        raise Http404
    return render_page(
        request,
        "web/connector.html",
        {"mcp_url": f"{settings.CONNECTOR_SITE_URL}/mcp"},
    )
