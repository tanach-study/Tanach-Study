"""This week's page: the parasha and haftara of the coming Shabbat, with the classes."""

import datetime

from django.http import HttpRequest, HttpResponse

from tssite.catalog.api import Lesson, torah
from tssite.core.files import file_url
from tssite.people.api import player_name
from tssite.schedules.api import parasha_of_week
from web.schemas import haftarot

from .common import Context, render_page

PROGRAM = "parashastudy"


def _part_order(part: Lesson) -> int:
    number = str(part.part or "")
    return int(number) if number.isdigit() else 0


def _players(sefer: str, slug: str) -> list[Context]:
    players: list[Context] = []
    parts = sorted(
        torah.parasha_records(sefer, slug),
        key=_part_order,
    )
    for i, part in enumerate(parts):
        teacher = part.teacher
        names = (
            (teacher.title, teacher.fname, teacher.mname, teacher.lname)
            if teacher
            else ("", "", None, "")
        )
        players.append(
            {
                "index": i,
                "hidden": False,
                "now_playing": f"{part.part_name or ''} {part.part or ''}",
                "title": part.part_title,
                "image": teacher.image_url if teacher else None,
                "teacher": player_name(*names),
                "bio": teacher.short_bio if teacher else "",
                "audio": file_url(part.audio),
                "tabs": None,
            }
        )
    return players


def _today() -> datetime.date:
    return datetime.date.today()


def this_week(request: HttpRequest) -> HttpResponse:
    weekly = parasha_of_week(_today())
    context: Context = {"weekly": weekly}
    if weekly:
        slugs = [slug for _, slug in weekly.parashot]
        data = haftarot()
        context["haftara"] = data.haftarot.get("+".join(slugs))
        context["haftara_note"] = data.note
        context["haftara_tradition"] = data.tradition
        context["sections"] = [
            {
                "label": slug.replace("-", " ").title(),
                "url": torah.parasha_path(sefer, slug),
                "players": _players(sefer, slug),
            }
            for sefer, slug in weekly.parashot
        ]
    return render_page(request, "web/this_week.html", context, program=PROGRAM)
