"""The head of a program landing page (block type "landing"): the class to start.

Every landing shows one card: a heading ("Today's class", "This week",
"Latest class" or "Start here"), a line of context (the date, the parasha), the
classes as links, and one Start button that goes to the first of them, or to the
block's own `start` link when there is none.

The page is cached and shared by every visitor (a `db_page`), so nothing here
depends on who is asking. The day is the one the home page's Today block uses:
New York's, with a new day released at 05:00.
"""

import datetime

from django.conf import settings
from hdate import HDate

from tssite.catalog.api import catalog, library, parasha_plus, torah
from tssite.core.paths import perek_path
from tssite.schedules.api import (
    DayKind,
    daily_parasha_plan,
    daily_plan,
    parasha_of_week,
)
from web.schemas import LandingBlock

from .common import Context
from .daf_yomi_card import daf_yomi_card
from .home_today import learning_day

TEHILLIM = "tehillim"


def _date_line(day: datetime.date) -> str:
    return f"{day:%A, %B} {day.day} · {HDate(day, hebrew=True).hebrew_date}"


def _link(label: str, url: str) -> Context:
    return {"label": label, "url": url}


def _perakim(day: datetime.date, only: str = "") -> list[Context]:
    """Today's perakim of the daily Tanach that have a class (only one sefer's,
    if `only` names it)."""
    plan = daily_plan(day, settings.DAILY_TANACH_START)
    links: list[Context] = []
    for sefer, perek in plan.perakim:
        if only and sefer != only:
            continue
        records = catalog.nach_perek_records(sefer, perek)
        if records:
            first = records[0]
            name = first.section_title or first.section
            links.append(_link(f"{name} {first.unit}", perek_path(sefer, perek)))
    return links


def _parasha(day: datetime.date) -> tuple[str, list[Context]]:
    plan = daily_parasha_plan(day)
    if plan.kind is DayKind.LEARN:
        return "", [
            _link(
                f"{torah.to_title_case(ref.parasha)}, part {ref.number}",
                f"{torah.parasha_path(ref.sefer, ref.parasha)}?part={ref.number}",
            )
            for ref in plan.parts
        ]
    if plan.kind is DayKind.REVIEW:
        return "Shabbat: review this week's parasha", []
    return (plan.reason[0] if plan.reason else "No class today"), []


def _parasha_plus(day: datetime.date) -> tuple[str, list[Context]]:
    week = parasha_of_week(day)
    if week is None:
        return "A holiday reading this Shabbat", []
    links: list[Context] = []
    for sefer, slug in week.parashot[:1]:
        for track, title in parasha_plus.week_tracks(sefer, slug):
            links.append(
                _link(title, f"{parasha_plus.sefer_path(track, sefer)}?part={slug}")
            )
    return f"Parashat {week.name_en}", links


def today_card(block: LandingBlock) -> Context:
    """What marketing/landing.html shows in the card."""
    heading = "Start here"
    context = ""
    links: list[Context] = []
    if block.today in ("tanach", "tehillim"):
        day = learning_day()
        only = TEHILLIM if block.today == "tehillim" else ""
        links = _perakim(day, only)
        if links:
            heading, context = "Today's class", _date_line(day)
    elif block.today == "parasha":
        day = learning_day()
        note, links = _parasha(day)
        heading, context = "Today's class", note or _date_line(day)
    elif block.today == "parasha-plus":
        heading = "This week"
        context, links = _parasha_plus(learning_day())
    elif block.today == "daf-yomi":
        day = learning_day()
        card = daf_yomi_card(day)
        heading, context = "Today's daf", f"Daf Yomi · {_date_line(day)}"
        if card.recorded:
            teacher = f" with {card.teacher}" if card.teacher else ""
            links = [_link(f"{card.label}{teacher}", card.url)]
        else:
            links = [_link(f"{card.label}: read it on Sefaria", card.url)]
    elif block.today == "latest":
        row = library.latest(block.program)
        if row is not None:
            heading = "Latest class"
            context = " · ".join(x for x in (row.date, row.teacher) if x)
            links = [_link(row.title, row.url)]
    first = links[0] if links else None
    return {
        "heading": heading,
        "context": context,
        "links": links,
        "start_url": first["url"] if first else block.start.href,
        "start_label": "Start" if first else block.start.label,
    }
