"""The front door: the top bar on every public page and the Today block on the
home page (tracker items N1, J3a, J2).

Both are the same for every visitor, because the pages that carry them are
cached and shared. Nothing here reads `request.user`: a signed-in visitor's
"Today" and "My learning" links are swapped in by the browser from the
`ts_signed_in` hint cookie (web/static/web/js/front-door.js).

There is no decision behind the navigation itself, so it ships on. A link is
only drawn while the feature behind it is on (`DoorLink.flag`), so the bar can
never point at a page that answers 404.
"""

import datetime
from dataclasses import dataclass

from django.conf import settings
from django.utils.translation import gettext, gettext_noop

from tssite.catalog.api import TrackUnit, talmud, torah
from tssite.content.api import SummaryView, summaries_for_units
from tssite.schedules.api import (
    DayKind,
    Schedule,
    Week,
    featured_by_slug,
    hebrew_date,
    local_today,
    schedule_day,
    week_for,
)

from .common import Context
from .learner import StepView, long_day, step_views

# The day on these cached pages is the day in New York, like /parasha-study/this-week/
PAGE_TIMEZONE = "America/New_York"

SHNAYIM_SLUG = "shnayim-leyom"
DAILY_PARASHA_SLUG = "daily-parasha"

TODAY_URL = "/accounts/today/"
MY_LEARNING_URL = "/accounts/me/"


@dataclass(frozen=True)
class DoorLink:
    key: str
    label: str
    url: str
    # The name of the setting that must be on for the link to show; "" when the
    # page has no switch and is always there
    flag: str = ""

    @property
    def on(self) -> bool:
        return not self.flag or bool(getattr(settings, self.flag))


# In the order of the bar. Sign in comes first (it is a different link for a
# signed-in visitor: see signed_in_links) and is on only while Google sign-in is.
LINKS: tuple[DoorLink, ...] = (
    DoorLink(
        "sign-in", gettext_noop("Sign in"), "/accounts/login/", "GOOGLE_LOGIN_ENABLED"
    ),
    DoorLink("schedules", gettext_noop("Schedules"), "/schedules/"),
    DoorLink("videos", gettext_noop("Videos"), "/videos/"),
    DoorLink("teachers", gettext_noop("Teachers"), "/teachers/"),
    DoorLink("listen", gettext_noop("Listen"), "/tanach-study/teamim/"),
    DoorLink("library", gettext_noop("Library"), "/library/"),
    DoorLink("search", gettext_noop("Search"), "/search/"),
    # The new public pages (Integration 02), each only while its feature is on:
    # Ask (spec 52; D-18, D-24), quizzes (spec 63) and games (spec 77; D-26).
    # The signed-in pages (playlists, notes, groups…) are reached from My learning.
    DoorLink("ask", gettext_noop("Ask"), "/ask/", "ASK_ENABLED"),
    DoorLink("quizzes", gettext_noop("Quizzes"), "/quizzes/", "QUIZZES_ENABLED"),
    DoorLink("games", gettext_noop("Games"), "/games/", "GAMES_ENABLED"),
)

# What a signed-in visitor sees in place of "Sign in"
SIGNED_IN_LINKS: tuple[DoorLink, ...] = (
    DoorLink("today", gettext_noop("Today"), TODAY_URL, "GOOGLE_LOGIN_ENABLED"),
    DoorLink(
        "my-learning",
        gettext_noop("My learning"),
        MY_LEARNING_URL,
        "GOOGLE_LOGIN_ENABLED",
    ),
)


def _shown(links: tuple[DoorLink, ...]) -> list[Context]:
    return [
        {"key": link.key, "label": gettext(link.label), "url": link.url}
        for link in links
        if link.on
    ]


def door_context() -> Context:
    """What partials/front_door.html and the footers need, for every template."""
    return {
        "door_links": _shown(LINKS),
        "door_signed_in_links": _shown(SIGNED_IN_LINKS),
        "door_policy_links": [
            {"label": gettext("Privacy"), "url": "/privacy/"},
            {"label": gettext("Terms"), "url": "/terms/"},
        ],
    }


# --- the Today block on the home page ---------------------------------------


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return datetime.datetime.now(datetime.UTC)


def _first_summary(summaries: list[SummaryView]) -> Context | None:
    """The summary to show: the first paragraph of the first one (English first)."""
    if not summaries:
        return None
    first = summaries[0]
    return {
        "language": first.language,
        "direction": first.direction,
        "text": first.paragraphs[0] if first.paragraphs else "",
        "credit": first.credit_line,
    }


def _plan(
    schedule: Schedule, day: datetime.date
) -> tuple[DayKind, list[StepView], str]:
    plan = schedule_day(
        schedule,
        day,
        list(schedule.schedulepause_set.all()),
        None,
        schedule.calendar,
    )
    steps: tuple[TrackUnit, ...] = plan.steps if plan.kind == DayKind.LEARN else ()
    views = step_views(list(steps))
    if plan.kind == DayKind.LEARN:
        return plan.kind, views, plan.note
    if plan.kind == DayKind.REST and plan.reason:
        english, _hebrew = plan.reason
        return plan.kind, [], gettext("No class today: %(why)s") % {"why": english}
    if plan.kind == DayKind.NOT_STARTED and plan.next_day:
        return (
            plan.kind,
            [],
            gettext("Starts %(day)s") % {"day": long_day(plan.next_day)},
        )
    return plan.kind, [], gettext("No class today")


def _shnayim(day: datetime.date) -> Context | None:
    schedule = featured_by_slug(SHNAYIM_SLUG)
    if schedule is None:
        return None
    kind, steps, note = _plan(schedule, day)
    summaries = summaries_for_units(step.unit_id for step in steps)
    return {
        "url": f"/schedules/{SHNAYIM_SLUG}/",
        "note": note,
        "learning": kind == DayKind.LEARN,
        "steps": [
            {
                "label": step.label,
                "hebrew": step.hebrew,
                "url": step.url,
                "summary": _first_summary(summaries.get(step.unit_id, [])),
            }
            for step in steps
        ],
    }


def _week(day: datetime.date) -> Context | None:
    week: Week | None = week_for(day, "diaspora")
    if week is None:
        return None
    return {
        "name": week.name_en or week.holiday_en,
        "hebrew": week.name_he or week.holiday_he,
        "is_holiday": week.is_holiday,
        # (custom, haftara), Sephardim first
        "haftarot": week.haftarot,
        "parasha_urls": [
            torah.parasha_path(sefer, slug) for sefer, slug in week.parashot
        ],
        "url": "/parasha-study/this-week/",
    }


def _daily_parasha(day: datetime.date) -> Context | None:
    schedule = featured_by_slug(DAILY_PARASHA_SLUG)
    if schedule is None:
        return None
    _kind, steps, _note = _plan(schedule, day)
    return {
        "url": f"/schedules/{DAILY_PARASHA_SLUG}/",
        "steps": [{"label": s.label, "url": s.url} for s in steps],
    }


def _daf(day: datetime.date) -> Context:
    masechet, number = talmud.daf_yomi(day)
    return {
        "label": talmud.daf_label(masechet, number),
        "hebrew": talmud.daf_label_he(masechet, number),
        "url": "/talmud-study/today/",
    }


def today_block() -> Context:
    """What the home page's "Today" block shows (block type "today")."""
    day = local_today(PAGE_TIMEZONE, _now())
    return {
        "date": long_day(day),
        "hebrew_date": hebrew_date(day),
        "shnayim": _shnayim(day),
        "week": _week(day),
        "daily_parasha": _daily_parasha(day),
        "daf": _daf(day),
        "whatsapp_group_url": settings.WHATSAPP_GROUP_URL,
        "sign_in_on": settings.GOOGLE_LOGIN_ENABLED,
        "today_url": TODAY_URL,
    }
