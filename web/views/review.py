"""Review mode (S27, spec 62): a few flashcards from perakim the learner marked
learned a week or a month ago.

Private, never cached, and a 404 while REVIEW_ENABLED is off (D-18 decides who
writes the cards). The page opens on any day, שבת too, if the learner opens it;
nothing prompts for it on a rest day (Today hides its card then).

* GET  /accounts/review/              the due perakim and their cards (page)
* POST /accounts/review/<unit_id>/    {"result": "good"|"again", "day": ...}
"""

import datetime

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict

from tssite.progress.api import ReviewResult, answer_review, due_reviews, review_enabled
from tssite.schedules.api import local_today

from .common import Context
from .learner import learner_settings, render_learner
from .private import bad_request, local_day, parse_body, signed_in_user


def _require_review() -> None:
    if not review_enabled():
        raise Http404


def _now() -> datetime.datetime:
    return timezone.now()


def _today(user: User) -> datetime.date:
    return local_today(learner_settings(user).timezone, _now())


def review_page(request: HttpRequest) -> HttpResponse:
    _require_review()
    return _review_page(request)


@login_required
@require_GET
def _review_page(request: HttpRequest) -> HttpResponse:
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    context: Context = {
        "page_title": "Quick review",
        "reviews": due_reviews(user, _today(user)),
    }
    return render_learner(request, "accounts/review.html", context, "today")


class AnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: ReviewResult
    day: datetime.date | None = None


def _message(due_on: datetime.date | None, today: datetime.date) -> str:
    if due_on is None:
        return "Well done. That perek's reviews are finished."
    days = (due_on - today).days
    if days <= 3:
        return f"It will come back on {due_on:%A}."
    if days <= 10:
        return "See you in about a week."
    return "See you in about a month."


@require_POST
def review_answer(request: HttpRequest, unit_id: int) -> HttpResponse:
    _require_review()
    user = signed_in_user(request)
    if user is None:
        return JsonResponse({"error": "not signed in"}, status=401)
    body = parse_body(request, AnswerBody)
    if body is None:
        return bad_request()
    today = local_day(body.day, _now())
    item = answer_review(user, unit_id, body.result, today)
    if item is None:
        return JsonResponse({"error": "nothing to review"}, status=404)
    return JsonResponse(
        {
            "due_on": item.due_on.isoformat() if item.due_on else None,
            "message": _message(item.due_on, today),
        }
    )
