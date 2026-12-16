import uuid
from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import redirect
from django.urls import path, re_path
from django.views.decorators.cache import cache_control
from django.views.generic import RedirectView, TemplateView

from web.schemas import TodayBlock, marketing_pages

from .views import (
    daily_parasha,
    marketing,
    mishna,
    pages,
    parasha,
    parasha_plus,
    schedules,
    talmud,
    tanach,
    teachers,
    this_week,
)


def cdn[**P](
    view: Callable[P, HttpResponse], seconds: int
) -> Callable[P, HttpResponse]:
    """Let a CDN keep the page for `seconds`; browsers only for a minute or so.

    Pages built only from JSON files get the long time, pages that read the
    database the short one (see the settings). Error pages are raised, not
    returned, so they are never marked cacheable.
    """
    return cache_control(
        public=True, max_age=settings.BROWSER_CACHE_SECONDS, s_maxage=seconds
    )(view)


def static_page[**P](view: Callable[P, HttpResponse]) -> Callable[P, HttpResponse]:
    return cdn(view, settings.STATIC_PAGE_CACHE_SECONDS)


def db_page[**P](view: Callable[P, HttpResponse]) -> Callable[P, HttpResponse]:
    return cdn(view, settings.PAGE_CACHE_SECONDS)


def _old_schedule_address(
    request: HttpRequest, schedule_id: uuid.UUID
) -> HttpResponsePermanentRedirect:
    return redirect(f"/schedules/{schedule_id}/", permanent=True)


# Every public path ends in a trailing slash, like the Gatsby site's. A request
# without one is redirected by Django's APPEND_SLASH handling.
urlpatterns = [
    path(
        "robots.txt",
        static_page(
            TemplateView.as_view(
                template_name="marketing/robots.txt", content_type="text/plain"
            )
        ),
    ),
    # The Squarespace site's address for the home page, with or without the slash
    # (without this, "/home" first gets APPEND_SLASH's redirect to "/home/")
    re_path(r"^home/?$", RedirectView.as_view(url="/", permanent=True)),
    path("manifest.webmanifest", static_page(pages.manifest)),
    path("this-week/", db_page(this_week.this_week)),
    path("mishna-study/parts/", static_page(pages.mishna_parts)),
    path("talmud-study/", static_page(pages.talmud_parts)),
    path("talmud-study/parts/", static_page(pages.talmud_parts)),
    path("yerushalmi/", static_page(pages.yerushalmi)),
    path("tanach-study/sefarim/<str:sefer>/", db_page(tanach.sefer)),
    path("tanach-study/perakim/<str:sefer>/<str:perek>/", db_page(tanach.perek)),
    path("parasha-study/sefarim/<str:sefer>/", db_page(parasha.sefer_page)),
    path(
        "parasha-study/perakim/<str:sefer>/<str:parasha>/",
        db_page(parasha.parasha_page),
    ),
    path("parasha-study/daily/", db_page(daily_parasha.daily_parasha)),
    # The Israel calendar used to have its own address
    path(
        "parasha-study/daily/israel/",
        RedirectView.as_view(
            url="/parasha-study/daily/?calendar=israel", permanent=True
        ),
    ),
    path("mishna-study/masechet/<str:seder>/<str:masechet>/", db_page(mishna.masechet)),
    path(
        "mishna-study/perek/<str:seder>/<str:masechet>/<str:perek>/",
        db_page(mishna.perek),
    ),
    path(
        "parasha-plus-study/sefarim/<str:track>/<str:sefer>/",
        db_page(parasha_plus.sefer),
    ),
    path("talmud-study/masechet/<str:seder>/<str:masechet>/", db_page(talmud.masechet)),
    path(
        "talmud-study/dapim/<str:seder>/<str:masechet>/<str:daf>/",
        db_page(talmud.daf),
    ),
    path("schedules/", db_page(schedules.schedule_list)),
    path("schedules/<uuid:schedule_id>/", db_page(schedules.schedule_detail)),
    # The old address of a schedule (/schedules without the slash is redirected
    # by APPEND_SLASH)
    path(
        "schedule/<uuid:schedule_id>",
        _old_schedule_address,
    ),
    path("teachers/", db_page(teachers.teacher_list)),
    path("teachers/<str:slug>/", db_page(teachers.teacher_page)),
]


# The marketing pages: one route per entry in web/data/marketing/pages.json
for _key, _page in marketing_pages().items():
    # A page with a Today block reads the database, so it is cached for less
    _cache = (
        db_page if any(isinstance(b, TodayBlock) for b in _page.blocks) else static_page
    )
    urlpatterns.append(
        path(
            _page.path.lstrip("/"),
            _cache(marketing.marketing_page),
            {"key": _key},
        )
    )
