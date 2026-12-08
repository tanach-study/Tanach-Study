import uuid
from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import redirect
from django.urls import include, path, re_path
from django.views.decorators.cache import cache_control
from django.views.generic import RedirectView, TemplateView

from web.schemas import TodayBlock, marketing_pages

from .views import (
    ask,
    games,
    dedications,
    groups,
    images,
    intros,
    library,
    marketing,
    mcp,
    mishna,
    pages,
    parasha,
    parasha_plus,
    pwa,
    quizzes,
    schedules,
    search,
    share,
    stats,
    talmud,
    tanach,
    teachers,
    teamim,
    transcripts,
    videos,
    voice,
    webhooks,
)
from .views import (
    print as print_views,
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
localized_patterns = [
    path("mishna-study/parts/", static_page(pages.mishna_parts)),
    path("talmud-study/today/", db_page(talmud.today)),
    path("talmud-study/", static_page(pages.talmud_parts)),
    path("talmud-study/parts/", static_page(pages.talmud_parts)),
    path("yerushalmi/", static_page(pages.yerushalmi)),
    # The continuous טעמים reading, what is recorded, and the text for a gap (spec 35)
    path("tanach-study/teamim/", db_page(teamim.continuous), name="teamim"),
    path(
        "tanach-study/teamim/coverage/",
        db_page(teamim.coverage),
        name="teamim_coverage",
    ),
    path("tanach-study/intros/", db_page(intros.intros), name="intros"),
    # Quizzes (spec 63; QUIZZES_ENABLED, waiting on D-26)
    path("quizzes/", db_page(quizzes.quizzes), name="quizzes"),
    path("quizzes/<int:quiz_id>/", db_page(quizzes.quiz), name="quiz"),
    # Games and Chidon prep (spec 77; GAMES_ENABLED, waiting on D-26)
    path("games/", db_page(games.games), name="games"),
    path("games/<slug:kind>/<slug:scope>/", db_page(games.game), name="game"),
    path("tanach-study/sefarim/<str:sefer>/", db_page(tanach.sefer)),
    path("tanach-study/perakim/<str:sefer>/<str:perek>/", db_page(tanach.perek)),
    path(
        "parasha-study/perakim/<str:sefer>/<str:parasha>/tikkun/",
        db_page(parasha.tikkun),
        name="tikkun",
    ),
    path("parasha-study/this-week/", db_page(parasha.this_week)),
    # Staff only and never cached: the same page with the pictures that are
    # still waiting for review (it sits before admin.site.urls in tsAdmin/urls)
    path(
        "admin/see-it/<str:sefer>/<str:perek>/",
        tanach.perek_preview,
        name="see-it-preview",
    ),
    path("credits/images/", db_page(images.credits), name="image-credits"),
    path("parasha-study/sefarim/<str:sefer>/", db_page(parasha.sefer_page)),
    path(
        "parasha-study/perakim/<str:sefer>/<str:parasha>/",
        db_page(parasha.parasha_page),
    ),
    path("mishna-study/year/", db_page(mishna.year_page)),
    path("mishna-study/year/<int:year>/", db_page(mishna.year_page)),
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
    # A featured schedule's readable address (after the uuid, which it would match)
    path("schedules/<slug:slug>/", db_page(schedules.schedule_by_slug)),
    # The old address of a schedule (/schedules without the slash is redirected
    # by APPEND_SLASH)
    path("videos/", db_page(videos.library)),
    path("videos/events/", db_page(videos.events)),
    # The library: every recording, filtered (the query string is part of the cache key)
    path("library/", db_page(library.index), name="library"),
    # Search (same results for everyone; never indexed)
    path("search/", db_page(search.results), name="search"),
    path("search/phrase/", db_page(search.phrase), name="search_phrase"),
    # Ask (spec 52): the page is the same for everyone; 404 until ASK_ENABLED
    path("ask/", static_page(ask.page), name="ask"),
    # How to add the connector to ChatGPT or Claude (spec 54); 404 until D-23
    path("connector/", static_page(mcp.connector_page), name="connector"),
    path("teachers/", db_page(teachers.teacher_list)),
    path("teachers/<str:slug>/", db_page(teachers.teacher_page)),
]


# Not translated: data, the print pages, redirects and the files the browser asks for
# by name, so one address each whatever the language
urlpatterns = [
    # Staff only and never cached: anonymous listening totals (spec 60); it sits
    # before admin.site.urls in tsAdmin/urls.py
    path("admin/insights/", stats.insights, name="insights"),
    # The anonymous play counter (spec 60, D-36; never cached, 404 while off)
    path("stats/play/", stats.play, name="stats_play"),
    # The WhatsApp Cloud API's callback (never cached; see web/views/webhooks.py)
    path("hooks/whatsapp/", webhooks.whatsapp, name="whatsapp_webhook"),
    # SMS replies (spec 75; a 404 until SMS_ENABLED; never cached)
    path("hooks/sms/", webhooks.sms, name="sms_webhook"),
    # Telegram bot updates (spec 75; a 404 until TELEGRAM_ENABLED; never cached)
    path("hooks/telegram/", webhooks.telegram, name="telegram_webhook"),
    # The Alexa skill (spec 78; a 404 until ALEXA_ENABLED, D-19; never cached)
    path("hooks/alexa/", voice.alexa, name="alexa_webhook"),
    # Printable pages: one perek, and the week's packet (404 until D-17)
    path(
        "print/perek/<str:sefer>/<str:perek>/",
        db_page(print_views.perek),
        name="print_perek",
    ),
    path(
        "print/sefer/<str:sefer>/",
        db_page(print_views.sefer),
        name="print_sefer",
    ),
    path("print/week/", db_page(print_views.featured_week), name="print_week"),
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
    # A personal dedication's share page (spec 59): the same for everyone, never
    # indexed; 404 until DEDICATIONS_ENABLED (D-28)
    path(
        "d/<uuid:public_id>/",
        db_page(dedications.share),
        name="dedication_share",
    ),
    path("manifest.webmanifest", static_page(pwa.manifest)),
    # The service worker: from the root so it controls every page, and not
    # cached long (it sends no-cache itself) so a release reaches everyone
    path("sw.js", pwa.service_worker),
    path("offline/", static_page(pwa.offline)),
    # A group's invite link (spec 72; a 404 until GROUPS_ENABLED); noindex
    path("g/<uuid:token>/", db_page(groups.invite_landing), name="group_invite"),
    # Classes downloaded on this device (spec 70; a 404 until OFFLINE_DOWNLOADS_ENABLED)
    path("downloads/", static_page(pwa.downloads), name="downloads"),
    path("search/suggest/", db_page(search.suggest), name="search_suggest"),
    # A recording's published transcript, for the live player and captions (spec 48)
    path(
        "transcripts/<int:recording_id>.json",
        db_page(transcripts.segments_json),
        name="transcript_json",
    ),
    path(
        "transcripts/<int:recording_id>.vtt",
        db_page(transcripts.segments_vtt),
        name="transcript_vtt",
    ),
    # Follow the pasuk and podcast chapters (spec 49): published/confirmed only
    path(
        "transcripts/<int:recording_id>/markers.json",
        db_page(transcripts.markers_json),
        name="transcript_markers",
    ),
    path(
        "transcripts/<int:recording_id>/chapters.json",
        db_page(transcripts.chapters_json),
        name="transcript_chapters",
    ),
    # Word by word with the טעמים (spec 50): checked word timings only
    path(
        "teamim/<int:reading_id>/timings.json",
        db_page(teamim.timings),
        name="teamim_timings",
    ),
    # Ask's JSON endpoints: never cached (CloudFront no-cache for /ask/*, D-13)
    path("ask/query/", ask.query, name="ask_query"),
    path("ask/report/", ask.report, name="ask_report"),
    # The connector's MCP endpoint (spec 53): never cached, POST only. Both
    # spellings, since a POST cannot follow APPEND_SLASH's redirect.
    # Share a pasuk as a card (spec 57); 404s until SHARE_CARDS (D-17)
    path(
        "p/<str:sefer>/<int:perek>/<int:verse>/",
        db_page(share.landing),
        name="share_pasuk",
    ),
    path(
        "p/<str:sefer>/<int:perek>/<int:verse>.svg",
        db_page(share.card),
        name="share_card",
    ),
    path("mcp", mcp.endpoint, name="mcp"),
    path("mcp/", mcp.endpoint),
    # The personal connector (spec 76): a learner's OAuth token required; 404
    # until D-23 allows sign-in from AI tools
    path("mcp/me", mcp.personal_endpoint, name="mcp_me"),
    path("mcp/me/", mcp.personal_endpoint),
    path("", include("web.oauth_urls")),
    path(
        "tanach-study/teamim/text/<str:sefer>/<int:perek>/",
        db_page(teamim.text),
        name="teamim_text",
    ),
    path(
        "schedule/<uuid:schedule_id>",
        _old_schedule_address,
    ),
]


# The marketing pages: one route per entry in web/data/marketing/pages.json
for _key, _page in marketing_pages().items():
    # A page with a Today block reads the database and changes at midnight (New
    # York), so it is cached for the short time
    _cache = (
        db_page
        if any(isinstance(_block, TodayBlock) for _block in _page.blocks)
        else static_page
    )
    localized_patterns.append(
        path(
            _page.path.lstrip("/"),
            _cache(marketing.marketing_page),
            {"key": _key},
        )
    )
