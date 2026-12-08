"""Quizzes (J5a, J5b, spec 63): /quizzes/ and /quizzes/<id>/.

The quiz pages are public and the same for everyone (cached like other
database pages); quiz.js grades in the browser from data in the page. A
signed-in learner's answers are also saved through the private JSON endpoint
below, graded again on the server. Everything is a 404 while QUIZZES_ENABLED
is off (D-26: who writes the questions).

* GET  /quizzes/                     published quizzes, by perek, sefer, parasha
* GET  /quizzes/<id>/                one quiz
* POST /accounts/quizzes/attempt/    {"question": id, "answer": [indexes]}
"""

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict, Field

from tssite.content.api import published_quizzes, quiz_view
from tssite.progress.api import save_attempt

from .common import render_page
from .private import bad_request, parse_body, signed_in_user


def _require_quizzes() -> None:
    if not settings.QUIZZES_ENABLED:
        raise Http404


@require_GET
def quizzes(request: HttpRequest) -> HttpResponse:
    _require_quizzes()
    return render_page(
        request, "web/quizzes/index.html", {"groups": published_quizzes()}
    )


@require_GET
def quiz(request: HttpRequest, quiz_id: int) -> HttpResponse:
    _require_quizzes()
    found = quiz_view(quiz_id)
    if found is None or not found.questions:
        raise Http404
    return render_page(
        request,
        "web/quizzes/quiz.html",
        {
            "quiz": found,
            "grading": [q.as_json() for q in found.questions],
        },
    )


class AttemptBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: int = Field(ge=1)
    answer: list[int] = Field(max_length=8)


@require_POST
def attempt(request: HttpRequest) -> HttpResponse:
    # Quizzes and the games (spec 77) both save answers here
    if not (settings.QUIZZES_ENABLED or settings.GAMES_ENABLED):
        raise Http404
    user = signed_in_user(request)
    if user is None:
        return JsonResponse({"error": "not signed in"}, status=401)
    body = parse_body(request, AttemptBody)
    if body is None:
        return bad_request()
    correct = save_attempt(user, body.question, body.answer)
    if correct is None:
        return JsonResponse({"error": "no such question"}, status=404)
    return JsonResponse({"correct": correct})
