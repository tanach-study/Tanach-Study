"""The continuous טעמים reading (spec 35): the player, the map of what is
recorded, and the learner's place in it (private, under /accounts/)."""

from django.conf import settings
from django.contrib.auth.models import User
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseNotAllowed,
    JsonResponse,
)
from pydantic import BaseModel, ConfigDict, Field

from tssite.catalog.api import teamim
from tssite.library.api import BOOKS, gematriya, texts
from tssite.progress.api import continuous_state, save_continuous
from tssite.transcripts.api import checked_timings
from web.programs import DEFAULT_PROGRAM

from .common import render_page
from .private import bad_request, json_login_required, parse_body

MAX_SECONDS = 12 * 60 * 60


def _stop_json(stop: teamim.Stop) -> dict[str, object]:
    return {
        "k": stop.key,
        "s": stop.sefer,
        "l": stop.label,
        "h": stop.hebrew,
        "u": stop.url,
        "r": [{"i": r.id, "n": r.reader, "a": r.audio_url} for r in stop.readings],
    }


SCOPE_CHOICES = (
    ("all", "All of Tanach"),
    ("torah", "Torah"),
    ("neviim", "Nevi'im"),
    ("ketuvim", "Ketuvim"),
)


def continuous(request: HttpRequest) -> HttpResponse:
    """GET /tanach-study/teamim/?scope=all|torah|neviim|ketuvim|sefer:<slug>&start=<key>"""
    scope = teamim.valid_scope(request.GET.get("scope", "all")) or "all"
    sequence = teamim.teamim_sequence(scope)
    heard = sum(1 for stop in sequence if stop.readings)
    return render_page(
        request,
        "web/teamim/continuous.html",
        {
            "page_title": "Continuous טעמים reading",
            "scope": scope,
            "scopes": [
                {"value": value, "label": label, "on": value == scope}
                for value, label in SCOPE_CHOICES
            ],
            "sefarim": [
                {
                    "value": f"sefer:{b.key}",
                    "label": b.english,
                    "hebrew": b.hebrew,
                    "on": scope == f"sefer:{b.key}",
                }
                for b in BOOKS
            ],
            "stops": [_stop_json(s) for s in sequence],
            "start": request.GET.get("start", "")[:100],
            "count": len(sequence),
            "heard": heard,
            "missing": len(sequence) - heard,
        },
        program=DEFAULT_PROGRAM,
    )


def coverage(request: HttpRequest) -> HttpResponse:
    """GET /tanach-study/teamim/coverage/: every perek, recorded or not."""
    rows = []
    for item in teamim.coverage():
        have = set(item.recorded)
        rows.append(
            {
                "english": item.book.english,
                "hebrew": item.book.hebrew,
                "torah": item.book.file == "torah",
                "recorded": len(have),
                "total": item.total,
                "missing": item.total - len(have),
                "cells": [
                    {
                        "number": n,
                        "hebrew": gematriya(n),
                        "recorded": n in have,
                        "url": f"/tanach-study/perakim/{item.book.key}/{n}/"
                        if item.book.file != "torah"
                        else f"/parasha-study/sefarim/{item.book.key}/",
                    }
                    for n in range(1, item.total + 1)
                ],
            }
        )
    nach = [r for r in rows if not r["torah"]]
    return render_page(
        request,
        "web/teamim/coverage.html",
        {
            "page_title": "What is recorded with טעמים",
            "rows": rows,
            "nach_recorded": sum(int(str(r["recorded"])) for r in nach),
            "nach_total": sum(int(str(r["total"])) for r in nach),
            "torah_recorded": sum(int(str(r["recorded"])) for r in rows if r["torah"]),
            "torah_total": sum(int(str(r["total"])) for r in rows if r["torah"]),
        },
        program=DEFAULT_PROGRAM,
    )


def text(request: HttpRequest, sefer: str, perek: int) -> HttpResponse:
    """GET /tanach-study/teamim/text/<sefer>/<perek>/: the perek's verses with
    טעמים, for the player's "Read the text" when there is no recording."""
    book = next((b for b in BOOKS if b.key == sefer), None)
    if book is None:
        raise Http404
    chapters = texts.load_teamim_file(book.file)[book.key].hebrew
    if not 1 <= perek <= len(chapters):
        raise Http404
    return JsonResponse(
        {
            "verses": [
                {"n": i + 1, "h": gematriya(i + 1), "t": verse}
                for i, verse in enumerate(chapters[perek - 1])
            ]
        }
    )


class StateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reading: int | None = Field(default=None, ge=1)
    position: float = Field(default=0, ge=0, le=MAX_SECONDS)
    scope: str = "all"


def _state_json(reading: int | None, position: float, scope: str) -> dict[str, object]:
    return {"reading": reading, "position": position, "scope": scope}


@json_login_required
def state(request: HttpRequest, user: User) -> HttpResponse:
    """GET: where the learner stopped. POST {reading, position, scope}: save it.
    The phone and the computer read the same row."""
    if request.method == "GET":
        saved = continuous_state(user)
        if saved is None:
            return JsonResponse({"state": None})
        return JsonResponse(
            {"state": _state_json(saved.reading_id, saved.position, saved.scope)}
        )
    if request.method != "POST":
        return HttpResponseNotAllowed(["GET", "POST"])
    body = parse_body(request, StateBody)
    if body is None or teamim.valid_scope(body.scope) is None:
        return bad_request()
    saved = save_continuous(user, body.reading, body.position, body.scope)
    if saved is None:
        return JsonResponse({"error": "no such reading"}, status=404)
    return JsonResponse(
        {"state": _state_json(saved.reading_id, saved.position, saved.scope)}
    )


def timings(request: HttpRequest, reading_id: int) -> HttpResponse:
    """GET /teamim/<reading id>/timings.json: when each word of the reading is
    read (spec 50), checked timings only; 404 when there are none. {"reading":
    id, "chapter": the first perek, "words": [[chapter, verse, word_index,
    start_ms, end_ms], ...]} in reading order. word_index counts words as
    tssite.transcripts.text.verse_words does (a maqaf pair is one word)."""
    if not settings.TEAMIM_WORD_FOLLOW_ENABLED:
        raise Http404
    rows = checked_timings(reading_id)
    if not rows:
        raise Http404
    return JsonResponse(
        {
            "reading": reading_id,
            "chapter": rows[0].chapter,
            "words": [
                [r.chapter, r.verse, r.word_index, r.start_ms, r.end_ms] for r in rows
            ],
        },
        json_dumps_params={"separators": (",", ":")},
    )
