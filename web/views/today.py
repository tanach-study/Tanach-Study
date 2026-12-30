"""Today: the page a learner lands on after signing in (/accounts/today/).

It answers "what do I learn now?": the recording they stopped partway through,
today's two perakim (the daily Tanach every learner shares), and this week's
parasha. It is under /accounts/, so `AccountsMiddleware` marks it `no-store`,
and CloudFront's `/accounts/*` behavior never caches it: it is different for
every learner and must never be shared.

`position` is where the player reports how far a learner has listened, and
where the dock asks, on any device, where to resume a recording.
"""

import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods
from pydantic import BaseModel

from tssite.catalog.api import Lesson, catalog, lessons, torah, with_nodes
from tssite.core.files import file_url
from tssite.core.paths import perek_path
from tssite.media.api import Recording
from tssite.progress.api import latest_unfinished, positions_for, save_position
from tssite.schedules.api import MishnaYear, daily_plan, parasha_of_week

from .common import Context
from .marketing import chrome
from .mishna_year import plan_today
from .private import bad_request, json_login_required, parse_body
from .progress import recording_ids
from .tanach import teacher_name

# Until learners have a time zone setting, the day is New York's with no daylight
# saving (a fixed UTC-4), and a new day's classes are released at 05:00 there
# (09:00 UTC).
NEW_YORK = datetime.timezone(datetime.timedelta(hours=-4))
RELEASE_HOUR = 5


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return timezone.now()


def _clock(seconds: int) -> str:
    minutes, secs = divmod(max(0, seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def _greeting(user: User, local: datetime.datetime) -> str:
    part = (
        "Good morning"
        if local.hour < 12
        else "Good afternoon"
        if local.hour < 18
        else "Good evening"
    )
    name = user.first_name or user.get_username()
    return f"{part}, {name}"


def _label(lesson: Lesson) -> str:
    return f"{lesson.section_title or lesson.section} {lesson.unit}"


def _continue_card(user: User, today_urls: set[str]) -> Context | None:
    """The recording the learner stopped partway through, unless it is on this
    page already."""
    position = latest_unfinished(user)
    if position is None:
        return None
    found = lessons(with_nodes(Recording.objects.filter(id=position.recording_id)))
    if not found:
        return None
    lesson = found[0]
    url = perek_path(lesson.section, lesson.unit)
    return {
        "label": _label(lesson),
        "url": url,
        # The card plays the recording in the dock, from where they stopped
        "recording_id": lesson.id,
        "audio": file_url(lesson.audio),
        "teacher": teacher_name(lesson.teacher),
        "at": _clock(position.position_seconds),
        "left": _clock(position.seconds_left),
        "percent": min(
            100, position.position_seconds * 100 // position.duration_seconds
        ),
        "also_today": url in today_urls,
    }


def _perakim(pairs: tuple[tuple[str, str], ...]) -> list[Context]:
    cards: list[Context] = []
    for sefer, perek in pairs:
        records = catalog.nach_perek_records(sefer, perek)
        if not records:
            continue
        first = records[0]
        cards.append(
            {
                "label": _label(first),
                "title": first.unit_title,
                "url": perek_path(sefer, perek),
                "teacher": first.teacher,
            }
        )
    return cards


def _parasha(day: datetime.date) -> Context:
    week = parasha_of_week(day)
    if week is None:
        return {"holiday": True}
    links: list[Context] = []
    for sefer, slug in week.parashot:
        if torah.parasha_records(sefer, slug):
            links.append(
                {
                    "label": slug.replace("-", " ").title(),
                    "url": torah.parasha_path(sefer, slug),
                }
            )
    return {
        "holiday": False,
        "name": week.name_en,
        "hebrew": week.name_he,
        "shabbat": f"{week.shabbat:%B} {week.shabbat.day}",
        "links": links,
    }


def _mishna(user: User, day: datetime.date) -> Context | None:
    """Today's mishnayot of the learner's Mishna-in-a-year plan, if they have one."""
    plan = MishnaYear.objects.filter(user=user).first()
    if plan is None:
        return None
    today_plan = plan_today(plan, day)
    return {
        "ranges": [{"label": r.label, "url": r.url} for r in today_plan.ranges],
        "note": today_plan.note,
        "percent": today_plan.percent,
    }


@login_required
@require_GET
def today(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not isinstance(user, User):
        raise PermissionDenied
    now = _now().astimezone(NEW_YORK)
    day = (now - datetime.timedelta(hours=RELEASE_HOUR)).date()
    plan = daily_plan(day, settings.DAILY_TANACH_START)
    perakim = _perakim(plan.perakim)
    context: Context = chrome(request)
    context.update(
        {
            "page_title": "Today — Tanach Study",
            "greeting": _greeting(user, now),
            "date": f"{day:%A, %B} {day.day}",
            "perakim": perakim,
            "note": plan.note,
            "continue_card": _continue_card(user, {str(p["url"]) for p in perakim}),
            "parasha": _parasha(day),
            "mishna": _mishna(user, day),
        }
    )
    return render(request, "accounts/today.html", context)


MAX_SECONDS = 24 * 60 * 60


class PositionBody(BaseModel):
    recording: int
    position: int
    duration: int


def _millis(moment: datetime.datetime) -> int:
    return int(moment.timestamp() * 1000)


@require_http_methods(["GET", "POST"])
@json_login_required
def position(request: HttpRequest, user: User) -> HttpResponse:
    """POST: the player reports `{recording, position, duration}` (seconds).

    GET ?recordings=1,2: where the learner stopped in each, so the dock on any
    device can resume there. `now` and each `updated` are the server's clock in
    milliseconds: the dock compares ages, not times, so a device whose clock is
    off still picks the newer of its own place and this one.
    """
    if request.method == "GET":
        ids = recording_ids(request)
        if ids is None:
            return bad_request("recordings must be a comma-separated list of ids")
        return JsonResponse(
            {
                "now": _millis(timezone.now()),
                "positions": {
                    str(p.recording_id): {
                        "position": p.position_seconds,
                        "duration": p.duration_seconds,
                        "updated": _millis(p.updated_at) if p.updated_at else 0,
                    }
                    for p in positions_for(user, ids).values()
                },
            }
        )
    body = parse_body(request, PositionBody)
    if body is None:
        return bad_request()
    if not 0 <= body.position <= MAX_SECONDS or not 0 < body.duration <= MAX_SECONDS:
        return bad_request()
    if not save_position(user, body.recording, body.position, body.duration):
        return JsonResponse({"error": "no such recording"}, status=404)
    return JsonResponse({"ok": True})
