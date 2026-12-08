"""Ask (spec 52): the page, the question endpoint, reporting an answer, and
Ask a teacher.

* `GET /ask/` is a shell, the same for everyone (cached like any static page).
* `POST /ask/query/` and `POST /ask/report/` answer JSON and are never cached
  (CloudFront needs a no-cache behaviour for `/ask/*` that allows POST, D-13).
  No login: they read no session. A cross-site page cannot post to them: they
  need a JSON body (so a browser sends a CORS preflight we never answer) and
  any Origin header must be ours. A question's id comes back signed, so only
  the person who asked can report its answer or forward it.
* `POST /accounts/ask/teacher/` (private, signed in) sends an unanswered
  question to the teachers, behind the Turnstile captcha when its keys are set.

All of it is a 404 while ASK_ENABLED is off (D-24, D-18).
"""

from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from pydantic import BaseModel, Field

from tssite.ask.api import (
    AskDisabled,
    AskResult,
    CannotForward,
    RateLimited,
    ask,
    flag_answer,
    forward_to_teachers,
    visitor_key,
)
from tssite.core.captcha import captcha_enabled, captcha_ok

from .common import render_page
from .private import bad_request, json_login_required, parse_body

_SALT = "ask-question"
_ANSWER_SALT = "ask-answer"


def _require_on() -> None:
    if not settings.ASK_ENABLED:
        raise Http404


def client_address(request: HttpRequest) -> str:
    header = settings.CLIENT_ADDRESS_HEADER
    raw = str(request.META.get(header, "")) if header else ""
    if raw:
        # CloudFront-Viewer-Address is "address:port"; X-Forwarded-For a list
        raw = raw.split(",")[0].strip()
        return raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw
    return str(request.META.get("REMOTE_ADDR", ""))


def _same_site(request: HttpRequest) -> bool:
    origin = request.headers.get("Origin")
    if not origin:
        return True
    return origin in (f"https://{request.get_host()}", f"http://{request.get_host()}")


def _no_store(response: HttpResponse) -> HttpResponse:
    response["Cache-Control"] = "no-store, private"
    response["X-Robots-Tag"] = "noindex"
    return response


def page(request: HttpRequest) -> HttpResponse:
    _require_on()
    response = render_page(
        request,
        "web/ask/index.html",
        {
            "turnstile_site_key": settings.TURNSTILE_SITE_KEY
            if captcha_enabled()
            else "",
            "query_captcha": captcha_enabled() and settings.ASK_QUERY_CAPTCHA,
        },
    )
    response["X-Robots-Tag"] = "noindex"
    return response


class AskBody(BaseModel):
    q: str = Field(min_length=1, max_length=2000)
    captcha: str = ""


def result_json(result: AskResult) -> dict[str, object]:
    return {
        "kind": result.kind,
        "question": signing.dumps(result.question_id, salt=_SALT),
        "answer": signing.dumps(result.answer_id, salt=_ANSWER_SALT)
        if result.answer_id
        else None,
        "body": result.body,
        "label": result.label,
        "cached": result.cached,
        "listen": [
            {
                "label": item.label,
                "teacher": item.teacher,
                "at": item.at,
                "url": item.url,
                "quote": item.quote,
                "transcript": item.transcript,
            }
            for item in result.listen
        ],
        "verses": [
            {
                "ref": v.label,
                "ref_he": v.label_he,
                "hebrew": v.hebrew,
                "english": v.english,
                "sefaria": v.sefaria,
            }
            for v in result.verses
        ],
        # J19g: permitted outside teachers (D-10), links only
        "outside": [
            {
                "teacher": p.teacher,
                "title": p.title,
                "url": p.url,
                "at": p.at_seconds,
                "text": p.text,
            }
            for p in result.outside
        ],
    }


@csrf_exempt
@never_cache
@require_POST
def query(request: HttpRequest) -> HttpResponse:
    _require_on()
    if not _same_site(request) or request.content_type != "application/json":
        return _no_store(JsonResponse({"error": "forbidden"}, status=403))
    body = parse_body(request, AskBody)
    if body is None:
        return _no_store(bad_request())
    address = client_address(request)
    if settings.ASK_QUERY_CAPTCHA and not captcha_ok(body.captcha, address):
        return _no_store(JsonResponse({"error": "captcha"}, status=403))
    try:
        result = ask(body.q, visitor=visitor_key(address))
    except RateLimited:
        return _no_store(JsonResponse({"error": "rate_limited"}, status=429))
    except AskDisabled as error:
        raise Http404 from error
    except ValueError:
        return _no_store(bad_request("empty question"))
    return _no_store(JsonResponse(result_json(result)))


class ReportBody(BaseModel):
    answer: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=1000)


@csrf_exempt
@never_cache
@require_POST
def report(request: HttpRequest) -> HttpResponse:
    _require_on()
    if not _same_site(request) or request.content_type != "application/json":
        return _no_store(JsonResponse({"error": "forbidden"}, status=403))
    body = parse_body(request, ReportBody)
    if body is None:
        return _no_store(bad_request())
    try:
        answer_id = signing.loads(body.answer, salt=_ANSWER_SALT, max_age=7 * 86400)
    except signing.BadSignature:
        return _no_store(bad_request("unknown answer"))
    if not isinstance(answer_id, int) or not flag_answer(answer_id, body.note):
        return _no_store(bad_request("unknown answer"))
    return _no_store(JsonResponse({"reported": True}))


class TeacherBody(BaseModel):
    question: str = Field(min_length=1, max_length=200)
    captcha: str = ""


@require_POST
@json_login_required
def ask_teacher(request: HttpRequest, user: User) -> HttpResponse:
    _require_on()
    body = parse_body(request, TeacherBody)
    if body is None:
        return bad_request()
    if not captcha_ok(body.captcha, client_address(request)):
        return JsonResponse({"error": "captcha"}, status=403)
    try:
        question_id = signing.loads(body.question, salt=_SALT, max_age=7 * 86400)
    except signing.BadSignature:
        return bad_request("unknown question")
    if not isinstance(question_id, int):
        return bad_request("unknown question")
    try:
        forward_to_teachers(question_id, user)
    except CannotForward:
        return bad_request("already sent")
    return JsonResponse({"forwarded": True})
