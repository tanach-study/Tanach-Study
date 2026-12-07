"""Talmud Study: masechtot and dapim."""

import datetime

from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import TalmudLesson, catalog, talmud
from tssite.content.api import for_daf
from tssite.core.files import cdn_url, file_url
from tssite.media.api import videos_for_perek
from tssite.people.api import player_name
from tssite.schedules.api import local_today

from .common import Context, render_page

# These pages use the default theme, like the Gatsby site's did
PROGRAM = "tanachstudy"


def _sponsor(sponsor: str | None) -> str | None:
    return sponsor or None


def _players(records: list[TalmudLesson]) -> list[Context]:
    players: list[Context] = []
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
                # an imported recording (R. Joseph Salem's archive) plays from
                # its own address
                "audio": file_url(record.audio) or cdn_url(record.audio_url),
                "recording_id": record.id,
                "tabs": None,
            }
        )
    return players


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

    players = _players(records)

    return render_page(
        request,
        "web/talmud/daf.html",
        {
            "page_title": f"Seder {base.seder.title()} Masechet {base.masechet.title()} Daf {number}",
            "sponsor": _sponsor(base.masechet_sponsor),
            "previous_url": previous_url,
            "next_url": next_url,
            "players": players,
            "watch_cards": videos_for_perek(("talmud",), masechet, str(number)),
            "further": for_daf(masechet, str(number)),
            "sefaria_url": talmud.sefaria_link(masechet, number),
        },
        program=PROGRAM,
    )


PAGE_TIMEZONE = "America/New_York"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def today(request: HttpRequest) -> HttpResponse:
    """/talmud-study/today/: the day's daf of the Daf Yomi cycle. The day is
    ?date=YYYY-MM-DD if given, else today in New York (the daf changes at
    midnight there; a signed-in learner's Today page uses their own time zone)."""
    day = local_today(PAGE_TIMEZONE, _now())
    asked = request.GET.get("date", "")
    if asked:
        try:
            day = datetime.date.fromisoformat(asked)
        except ValueError as error:
            raise Http404 from error
    masechet, number = talmud.daf_yomi(day)
    records = talmud.daf_records(masechet.seder, masechet.slug, str(number))
    after_archive = talmud.MASECHTOT.index(masechet) > talmud.MASECHTOT.index(
        MENACHOT
    ) or (masechet == MENACHOT and number > MENACHOT_LAST)
    one_day = datetime.timedelta(days=1)
    return render_page(
        request,
        "web/talmud/today.html",
        {
            "page_title": f"Today's daf: {talmud.daf_label(masechet, number)}",
            "day": f"{day:%A, %B} {day.day}, {day.year}",
            "label": talmud.daf_label(masechet, number),
            "hebrew": talmud.daf_label_he(masechet, number),
            "players": _players(records),
            "watch_cards": videos_for_perek(("talmud",), masechet.slug, str(number)),
            "has_salem": any(r.series == talmud.SALEM_SERIES for r in records),
            "after_archive": after_archive,
            "salem_show": talmud.SALEM_SHOW,
            "sefaria_url": talmud.sefaria_link(masechet.slug, number),
            "daf_url": talmud.daf_path(masechet.seder, masechet.slug, str(number))
            if records
            else None,
            "previous": (day - one_day).isoformat(),
            "next": (day + one_day).isoformat(),
            "is_shabbat": day.weekday() == SHABBAT_WEEKDAY,
        },
        program=PROGRAM,
    )


SHABBAT_WEEKDAY = 5
MENACHOT = next(m for m in talmud.MASECHTOT if m.slug == "menahot")
MENACHOT_LAST = 110  # the archive's last daf
