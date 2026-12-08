"""My learning (/accounts/me/): streak, totals, this week, and a map of every
perek of Nach the learner has learned."""

import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from tssite.catalog.api import nach_units_by_sefer, talmud
from tssite.connector.api import oauth_enabled
from tssite.core.paths import perek_path
from tssite.library.api import SEFER_NAMES, gematriya
from tssite.progress.api import (
    Streak,
    goal_progress,
    learning_summary,
    note_count,
    siyumim_for,
    streak_for,
    sunday_of,
    week_of,
    week_totals,
)
from tssite.schedules.api import local_today, paused_days

from .common import Context
from .learner import active_schedule, learner_settings, render_learner
from .private import signed_in_user

DAY_LETTERS = ("א", "ב", "ג", "ד", "ה", "ו", "ש")  # Sunday to Shabbat


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock for this page)."""
    return timezone.now()


def streak_chip(streak: Streak) -> Context | None:
    """The small streak line on Today, or None before the first day."""
    if streak.current == 0:
        return None
    return {
        "count": streak.current,
        "days": "day" if streak.current == 1 else "days",
        "today": streak.today,
    }


@login_required
@require_GET
def me(request: HttpRequest) -> HttpResponse:
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    schedule = active_schedule(user)
    zone = schedule.timezone if schedule else learner_settings(user).timezone
    today = local_today(zone, _now())
    pauses = paused_days(schedule.schedulepause_set.all()) if schedule else set()
    streak = streak_for(user, today, pauses)
    summary = learning_summary(user)
    learned = summary.learned_unit_ids

    sefarim: list[Context] = []
    for sefer in nach_units_by_sefer():
        done = sum(1 for unit_id, _slug in sefer.units if unit_id in learned)
        sefarim.append(
            {
                "title": sefer.title,
                "hebrew": SEFER_NAMES.get(sefer.slug, ""),
                "done": done,
                "total": len(sefer.units),
                "complete": done == len(sefer.units),
                "perakim": [
                    {
                        "url": perek_path(sefer.slug, slug),
                        "label": f"{sefer.title} {slug}",
                        "short": gematriya(int(slug)) if slug.isdigit() else slug,
                        "learned": unit_id in learned,
                    }
                    for unit_id, slug in sefer.units
                ],
            }
        )
    total = sum(int(str(s["total"])) for s in sefarim)
    context: Context = {
        "page_title": "My learning",
        "streak": streak,
        "summary": summary,
        "total_perakim": total,
        "percent": summary.perakim * 100 // total if total else 0,
        "week": [
            {
                "letter": DAY_LETTERS[(day.weekday() + 1) % 7],
                "date": day.day,
                "counted": counted,
                "rest": rest,
                "today": day == today,
                "future": day > today,
            }
            for day, counted, rest in week_of(user, today)
        ],
        "this_week": week_totals(user, sunday_of(today)),
        "sefarim": sefarim,
        # My notes (spec 56), while NOTES_ENABLED is on
        "notes_enabled": settings.NOTES_ENABLED,
        "note_count": note_count(user) if settings.NOTES_ENABLED else 0,
        "shas": [
            {
                "title": masechet.title,
                "hebrew": masechet.hebrew,
                "done": len(dapim),
                "total": masechet.last_daf - 1,
                "dapim": [
                    {
                        "label": f"{masechet.title} {daf}",
                        "url": talmud.daf_path(masechet.seder, masechet.slug, str(daf)),
                        "learned": daf in dapim,
                    }
                    for daf in range(2, masechet.last_daf + 1)
                ],
            }
            for masechet, dapim in talmud.learned_dapim(set(learned))
        ],
        # Links to Playlists (spec 58) and Connected apps (spec 76), when on
        "playlists_enabled": settings.PLAYLISTS_ENABLED,
        "connections_enabled": oauth_enabled(),
    }
    # Spec 72 (off until D-21): a link to the learner's groups
    context["groups_on"] = settings.GROUPS_ENABLED
    # Spec 71 (off until D-21): the weekly goal next to the streak, and siyumim
    if settings.WEEKLY_GOALS_ENABLED:
        context["goals_on"] = True
        context["goal"] = goal_progress(user, today)
        context["goal_invalid"] = request.GET.get("goal") == "invalid"
    if settings.SIYUM_ENABLED:
        context["siyumim"] = [
            {
                "url": f"/accounts/siyum/{s.pk}/",
                "title": s.book.title if s.book else "",
                "hebrew": SEFER_NAMES.get(s.book.slug, "") if s.book else "",
            }
            for s in siyumim_for(user)[:6]
        ]
    return render_learner(request, "learner/me.html", context, "me")
