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
from tssite.connector.api import ANONYMOUS, Caller, enabled, handle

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


def caller_for(request: HttpRequest) -> Caller | HttpResponse:
    """Who is calling. Anonymous for now; the personal tools (spec 76) read a
    Bearer token here and answer 401 for a bad one."""
    return ANONYMOUS


@csrf_exempt
def endpoint(request: HttpRequest) -> HttpResponse:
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
    caller = caller_for(request)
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
