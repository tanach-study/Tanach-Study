"""Insights for Jesse (spec 60).

- POST /stats/play/: the anonymous beacon (STATS_BEACON_ENABLED, D-36). It
  counts a play or a completion for a recording and stores nothing about who
  sent it. Repeats from one client within 30 seconds count once; that check
  keeps a one-way hash of the address and browser in the cache for 30 seconds
  only, never in the database. Bots (by user agent) and floods (more than
  RATE_PER_MINUTE a minute) are dropped. Never cached.
- GET /admin/insights/: the staff dashboard (INSIGHTS_DASHBOARD_ENABLED): plays,
  minutes, completions, popular perakim and teachers, learners per track and
  reminder delivery, as totals. `?format=csv` downloads it for sponsors.
"""

import csv
import datetime
import hashlib
import json

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.db.models import Count, Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from tssite.library.api import perek_name
from tssite.media.api import DailyStat, count_event, looks_like_a_bot, stats_day
from tssite.progress.api import LearningDay, UnitCompletion
from tssite.reminders.api import OutboundMessage
from tssite.schedules.api import Schedule, ScheduleFollow

from .common import Context
from .private import signed_in_user

REPEAT_SECONDS = 30
RATE_PER_MINUTE = 60
PERIODS = (7, 30, 90, 365)
TOP = 20


def _now() -> datetime.datetime:
    return timezone.now()


def _client(request: HttpRequest, day: datetime.date) -> str:
    """A one-way hash of the sender for today, used only as a short-lived cache
    key (never stored)."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    address = forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")
    agent = request.META.get("HTTP_USER_AGENT", "")
    raw = f"{settings.SECRET_KEY}|{day.isoformat()}|{address}|{agent}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _empty(status: int = 204) -> HttpResponse:
    response = HttpResponse(status=status)
    response["Cache-Control"] = "no-store"
    return response


@csrf_exempt  # no cookies are sent or read; the body is only a recording id
@never_cache
@require_POST
def play(request: HttpRequest) -> HttpResponse:
    if not settings.STATS_BEACON_ENABLED:
        raise Http404
    if looks_like_a_bot(request.META.get("HTTP_USER_AGENT", "")):
        return _empty()
    try:
        body = json.loads(request.body or b"{}")
        recording_id = int(body["recording_id"])
        event = str(body["event"])
        seconds = int(body.get("seconds") or 0)
    except (ValueError, KeyError, TypeError):
        return _empty(400)
    now = _now()
    client = _client(request, stats_day(now))
    minute = now.strftime("%Y%m%d%H%M")
    rate_key = f"stats-rate:{client}:{minute}"
    cache.add(rate_key, 0, 70)
    try:
        if cache.incr(rate_key) > RATE_PER_MINUTE:
            return _empty(429)
    except ValueError:
        pass
    if not cache.add(f"stats:{client}:{recording_id}:{event}", 1, REPEAT_SECONDS):
        return _empty()
    count_event(recording_id, event, now, seconds)
    return _empty()


# --- The dashboard ---------------------------------------------------------------


def _period(request: HttpRequest) -> int:
    try:
        days = int(request.GET.get("days", "30"))
    except ValueError:
        days = 30
    return days if days in PERIODS else 30


def _bars(series: list[tuple[datetime.date, int]]) -> Context:
    """Server-drawn SVG bars (no chart library)."""
    width, height, gap = 720, 160, 2
    top = max((n for _d, n in series), default=0) or 1
    step = width / max(1, len(series))
    bars = [
        {
            "x": round(i * step, 1),
            "w": max(1.0, round(step - gap, 1)),
            "h": round(n * (height - 20) / top, 1),
            "y": round(height - n * (height - 20) / top, 1),
            "day": day,
            "n": n,
        }
        for i, (day, n) in enumerate(series)
    ]
    return {"bars": bars, "width": width, "height": height, "top": top}


def insights_context(end: datetime.date, days: int) -> Context:
    """Everything the dashboard shows, from aggregates only."""
    start = end - datetime.timedelta(days=days - 1)
    stats = DailyStat.objects.filter(day__gte=start, day__lte=end)
    totals = stats.aggregate(
        plays=Sum("plays"), completions=Sum("completions"), minutes=Sum("minutes")
    )
    by_day = {
        row["day"]: int(row["n"] or 0)
        for row in stats.values("day").annotate(n=Sum("plays"))
    }
    series = [
        (
            start + datetime.timedelta(days=i),
            by_day.get(start + datetime.timedelta(days=i), 0),
        )
        for i in range(days)
    ]
    perakim = [
        {
            "sefer": row["recording__part__unit__book__slug"],
            "title": row["recording__part__unit__book__title"] or "",
            "perek": row["recording__part__unit__slug"],
            "hebrew": perek_name(
                row["recording__part__unit__book__slug"],
                row["recording__part__unit__slug"],
            ),
            "plays": int(row["plays"] or 0),
            "completions": int(row["completions"] or 0),
        }
        for row in stats.values(
            "recording__part__unit__book__slug",
            "recording__part__unit__book__title",
            "recording__part__unit__slug",
        )
        .annotate(plays=Sum("plays"), completions=Sum("completions"))
        .order_by("-plays", "recording__part__unit__book__slug")[:TOP]
    ]
    teachers = [
        {
            "name": " ".join(
                p
                for p in (
                    row["recording__teacher__title"],
                    row["recording__teacher__fname"],
                    row["recording__teacher__lname"],
                )
                if p
            )
            or "—",
            "plays": int(row["plays"] or 0),
        }
        for row in stats.values(
            "recording__teacher__title",
            "recording__teacher__fname",
            "recording__teacher__lname",
        )
        .annotate(plays=Sum("plays"))
        .order_by("-plays")[:TOP]
    ]
    begin = datetime.datetime.combine(start, datetime.time(), tzinfo=datetime.UTC)
    finish = datetime.datetime.combine(
        end + datetime.timedelta(days=1), datetime.time(), tzinfo=datetime.UTC
    )
    followers = [
        {"name": row["schedule__name"], "n": row["n"]}
        for row in ScheduleFollow.objects.filter(active=True)
        .values("schedule__name")
        .annotate(n=Count("id"))
        .order_by("-n")
    ]
    personal = [
        {"track": row["track"], "n": row["n"]}
        for row in Schedule.objects.filter(owner__isnull=False, active=True)
        .values("track")
        .annotate(n=Count("id"))
        .order_by("-n")
    ]
    reminders = [
        {"channel": row["channel"], "status": row["status"], "n": row["n"]}
        for row in OutboundMessage.objects.filter(
            created_at__gte=begin, created_at__lt=finish
        )
        .values("channel", "status")
        .annotate(n=Count("id"))
        .order_by("channel", "status")
    ]
    return {
        "start": start,
        "end": end,
        "days": days,
        "periods": PERIODS,
        "plays": int(totals["plays"] or 0),
        "completions": int(totals["completions"] or 0),
        "minutes": int(totals["minutes"] or 0),
        "marked_learned": UnitCompletion.objects.filter(
            completed_at__gte=begin, completed_at__lt=finish
        ).count(),
        "active_learners": LearningDay.objects.filter(day__gte=start, day__lte=end)
        .values("user")
        .distinct()
        .count(),
        "chart": _bars(series),
        "perakim": perakim,
        "teachers": teachers,
        "followers": followers,
        "personal": personal,
        "reminders": reminders,
        "beacon_on": settings.STATS_BEACON_ENABLED,
    }


def _csv(context: Context) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="tanach-study-insights-{context["end"]}.csv"'
    )
    writer = csv.writer(response)
    writer.writerow(
        ["Tanach Study insights", f"{context['start']} to {context['end']}"]
    )
    writer.writerow(["Days are New York dates. Counts are anonymous."])
    writer.writerow([])
    writer.writerow(["Plays", context["plays"]])
    writer.writerow(["Completions (90% heard)", context["completions"]])
    writer.writerow(["Minutes listened", context["minutes"]])
    writer.writerow(["Perakim marked learned", context["marked_learned"]])
    writer.writerow(["Active learners", context["active_learners"]])
    writer.writerow([])
    writer.writerow(["Sefer", "Perek", "Hebrew", "Plays", "Completions"])
    perakim = context["perakim"]
    assert isinstance(perakim, list)
    for row in perakim:
        writer.writerow(
            [
                row["title"] or row["sefer"],
                row["perek"],
                row["hebrew"],
                row["plays"],
                row["completions"],
            ]
        )
    return response


@never_cache
@require_GET
def insights(request: HttpRequest) -> HttpResponse:
    if not settings.INSIGHTS_DASHBOARD_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None or not user.is_staff:
        return redirect_to_login(request.get_full_path(), "/admin/login/")
    context = insights_context(stats_day(_now()), _period(request))
    if request.GET.get("format") == "csv":
        return _csv(context)
    context["page_title"] = "Insights"
    return render(request, "staff/insights.html", context)
