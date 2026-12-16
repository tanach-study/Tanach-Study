"""This week's page: the parasha and haftara of the coming Shabbat, with the classes."""

import datetime

from django.http import HttpRequest, HttpResponse, HttpResponsePermanentRedirect

from tssite.catalog.api import Lesson, torah
from tssite.core.files import file_url
from tssite.people.api import player_name
from tssite.schedules.api import parasha_of_week
from web.schemas import ShabbatHaftara, haftarot

from .common import Context, render_page

PROGRAM = "parashastudy"
TRADITIONS = ("sephardic", "ashkenazi", "chabad")
DEFAULT_TRADITION = TRADITIONS[0]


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


def _address(tradition: str) -> str:
    """The one address of a tradition's page (the default has no query string)."""
    if tradition == DEFAULT_TRADITION:
        return "/this-week/"
    return f"/this-week/?tradition={tradition}"


def _reading(row: ShabbatHaftara, tradition: str) -> str:
    if tradition == "ashkenazi":
        return row.ashkenazi
    if tradition == "chabad":
        return row.chabad
    return row.sephardic


def this_week(request: HttpRequest) -> HttpResponse:
    # Every query string is its own CloudFront cache entry, so only the canonical
    # ones are served: anything else (an unknown tradition, the default spelled
    # out, repeated or extra parameters) is redirected to its canonical address.
    tradition = request.GET.get("tradition", DEFAULT_TRADITION)
    if tradition not in TRADITIONS:
        tradition = DEFAULT_TRADITION
    canonical = _address(tradition)
    if request.get_full_path() != canonical:
        return HttpResponsePermanentRedirect(canonical)
    weekly = parasha_of_week(_today())
    context: Context = {"weekly": weekly}
    context["tradition"] = tradition
    context["canonical"] = canonical
    context["traditions"] = [
        {
            "key": key,
            "label": key.title(),
            "url": _address(key),
        }
        for key in TRADITIONS
    ]
    if weekly:
        row = haftarot().shabbatot.get(weekly.shabbat.isoformat())
        if row:
            mine = _reading(row, tradition)
            context["haftara"] = mine
            context["others"] = [
                {"label": key.title(), "reading": _reading(row, key)}
                for key in TRADITIONS
                if key != tradition and _reading(row, key) != mine
            ]
        context["source"] = haftarot().source
        context["sections"] = [
            {
                "label": slug.replace("-", " ").title(),
                "url": torah.parasha_path(sefer, slug),
                "players": _players(sefer, slug),
            }
            for sefer, slug in weekly.parashot
        ]
    return render_page(request, "web/this_week.html", context, program=PROGRAM)
