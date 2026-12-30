"""The pre-Shabbat packet: a week's daily perakim with their summaries, to print.

The daily Tanach (`daily_plan`) learns two perakim a day, Shabbat included. The
packet gathers one week of them, Sunday to Shabbat, each with its published
summary in full, on a page laid out for paper: no menu, no player, one perek to a
page. It is printed before Shabbat, so Shabbat's own perakim are in it too.

`?week=YYYY-MM-DD` picks the week that holds that date; without it the page shows
the week that ends on the coming Shabbat (today's learning day, as on the home
page). Every visitor gets the same page, so it is cached like other database pages.
"""

import datetime
from dataclasses import dataclass

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from hdate import HDate

from tssite.catalog.api import catalog
from tssite.core.paths import perek_path
from tssite.library.api import Book, summaries
from tssite.schedules.api import daily_plan

from .common import Context
from .home_today import learning_day

PATH = "/tanach-study/shabbat-packet/"
# Sunday to Shabbat
DAYS = 7


@dataclass(frozen=True)
class PacketPerek:
    label: str
    url: str
    summaries: list[summaries.PrintedSummary]


@dataclass(frozen=True)
class PacketDay:
    date: str
    hebrew_date: str
    # Why there is no class that day; "" otherwise
    note: str
    perakim: list[PacketPerek]


def week_start(day: datetime.date) -> datetime.date:
    """The Sunday on or before `day`."""
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def _asked_week(request: HttpRequest) -> datetime.date | None:
    value = request.GET.get("week", "")
    try:
        return week_start(datetime.date.fromisoformat(value)) if value else None
    except ValueError:
        return None


def _sefer_titles(sefarim: set[str]) -> dict[str, str]:
    rows = Book.objects.filter(
        group__corpus__key__in=catalog.NACH_DIVISIONS, slug__in=sefarim
    ).values_list("slug", "title")
    return {slug: title or slug.title() for slug, title in rows}


def _day_name(day: datetime.date) -> str:
    weekday = "Shabbat" if day.weekday() == 5 else f"{day:%A}"
    return f"{weekday}, {day:%B} {day.day}"


def _address(sunday: datetime.date) -> str:
    return f"{PATH}?week={sunday.isoformat()}"


def packet_days(sunday: datetime.date) -> list[PacketDay]:
    """The days of the week from `sunday`, each with its perakim and summaries."""
    plans = [
        daily_plan(sunday + datetime.timedelta(days=n), settings.DAILY_TANACH_START)
        for n in range(DAYS)
    ]
    perakim = [pair for plan in plans for pair in plan.perakim]
    titles = _sefer_titles({sefer for sefer, _ in perakim})
    found = summaries.printed_for_perakim(perakim, catalog.NACH_DIVISIONS)
    return [
        PacketDay(
            date=_day_name(plan.day),
            hebrew_date=HDate(plan.day, hebrew=True).hebrew_date,
            note=plan.note,
            perakim=[
                PacketPerek(
                    label=f"{titles.get(sefer, sefer.title())} {perek}",
                    url=perek_path(sefer, perek),
                    summaries=found.get((sefer, perek), []),
                )
                for sefer, perek in plan.perakim
            ],
        )
        for plan in plans
    ]


def shabbat_packet(request: HttpRequest) -> HttpResponse:
    current = week_start(learning_day())
    sunday = _asked_week(request) or current
    shabbat = sunday + datetime.timedelta(days=DAYS - 1)
    days = packet_days(sunday)
    week = datetime.timedelta(days=7)
    context: Context = {
        "days": days,
        "missing": sum(
            1 for day in days for perek in day.perakim if not perek.summaries
        ),
        "range": f"{sunday:%B} {sunday.day} – {shabbat:%B} {shabbat.day}, "
        f"{shabbat.year}",
        "shabbat_hebrew": HDate(shabbat, hebrew=True).hebrew_date,
        "canonical": PATH if sunday == current else _address(sunday),
        "previous_url": _address(sunday - week),
        "next_url": _address(sunday + week),
        "this_week_url": None if sunday == current else PATH,
    }
    return render(request, "web/shabbat_packet.html", context)
