"""Talmud Study: masechtot and dapim."""

from django.http import Http404, HttpRequest, HttpResponse

from tssite.core.files import file_url
from tssite.library.api import TalmudSponsor, catalog, talmud
from tssite.people.api import player_name

from .common import render_page

# These pages use the default theme, like the Gatsby site's did
PROGRAM = "tanachstudy"


def _sponsor(sponsor: TalmudSponsor | None) -> str | None:
    return str(sponsor) if sponsor else None


def masechet(request: HttpRequest, seder: str, masechet: str) -> HttpResponse:
    records = talmud.masechet_records(seder, masechet)
    if not records:
        raise Http404
    base = records[0]
    dapim = list(dict.fromkeys(str(record.daf) for record in records))
    return render_page(
        request,
        "web/talmud/masechet.html",
        {
            # Division sponsors do not exist for the Talmud
            "masechet_title": masechet.title(),
            "sponsor": _sponsor(base.masechet_sponsor),
            # The masechet pages link to teachers with a plain <a href>
            "teachers": [
                {**teacher, "url": teacher["url"].rstrip("/")}
                for teacher in catalog.teachers_of(records)
            ],
            "dapim": [
                {"label": f"Daf {daf}", "url": talmud.daf_path(seder, masechet, daf)}
                for daf in dapim
            ],
        },
        program=PROGRAM,
    )


def daf(request: HttpRequest, seder: str, masechet: str, daf: str) -> HttpResponse:
    records = talmud.daf_records(seder, masechet, daf)
    if not records:
        raise Http404
    base = records[0]

    # As on the Gatsby site, the neighbors are the numbers before and after,
    # whether or not those dapim exist
    order = talmud.daf_order(seder, masechet)
    number = int(daf)
    position = order.index(str(number))
    previous_url = (
        talmud.daf_path(seder, masechet, str(number - 1)) if position > 0 else None
    )
    next_url = (
        talmud.daf_path(seder, masechet, str(number + 1))
        if position < len(order) - 1
        else None
    )

    players = []
    for record in records:
        teacher = record.teacher
        names = (
            (teacher.title, teacher.fname, teacher.mname, teacher.lname)
            if teacher
            else ("", "", None, "")
        )
        players.append(
            {
                "index": None,
                "hidden": False,
                "now_playing": f"Daf {record.daf}",
                "title": record.daf,
                "image": teacher.image_url if teacher else None,
                "teacher": player_name(*names),
                "bio": teacher.short_bio if teacher else "",
                "audio": file_url(record.audio),
                "tabs": None,
            }
        )

    return render_page(
        request,
        "web/talmud/daf.html",
        {
            "page_title": f"Seder {base.seder.title()} Masechet {base.masechet.title()} Daf {number}",
            "sponsor": _sponsor(base.masechet_sponsor),
            "previous_url": previous_url,
            "next_url": next_url,
            "players": players,
            "sefaria_url": talmud.sefaria_link(masechet, number),
        },
        program=PROGRAM,
    )
