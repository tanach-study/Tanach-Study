"""The calendar addresses.

/feeds/ics/schedule/<token>.ics is a learner's own schedule. The token is the
secret (the learner can replace it), the answer is never cached anywhere
(`private, no-store`), and a wrong token is a 404. It is not under /accounts/,
so CloudFront needs a no-cache behaviour for /feeds/ics/* (decision D-13).

/feeds/ics/featured/<slug>.ics is a featured schedule's, the same for everyone,
so it can be cached.
"""

import datetime
import uuid

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.views.decorators.http import require_GET

from tssite.feeds.ics import calendar, schedule_events
from tssite.schedules.api import (
    Schedule,
    featured_by_slug,
    local_today,
    schedule_for_feed_token,
)


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return datetime.datetime.now(datetime.UTC)


def _response(schedule: Schedule, name: str) -> HttpResponse:
    now = _now()
    today = local_today(schedule.timezone, now)
    body = calendar(name, schedule_events(schedule, today), now)
    response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = 'inline; filename="tanach-study.ics"'
    return response


@require_GET
def personal(request: HttpRequest, token: uuid.UUID) -> HttpResponse:
    schedule = schedule_for_feed_token(token)
    if schedule is None:
        raise Http404
    response = _response(schedule, f"Tanach Study: {schedule.name}")
    response["Cache-Control"] = "private, no-store"
    return response


@require_GET
def featured(request: HttpRequest, slug: str) -> HttpResponse:
    schedule = featured_by_slug(slug)
    if schedule is None:
        raise Http404
    response = _response(schedule, f"Tanach Study: {schedule.name}")
    seconds = settings.PAGE_CACHE_SECONDS
    response["Cache-Control"] = (
        f"public, max-age={settings.BROWSER_CACHE_SECONDS}, s-maxage={seconds}"
    )
    return response
