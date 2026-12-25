"""The marketing pages: home, About, the program landings, Emunah Study and so on.

Each page is an entry in web/data/marketing/pages.json: a title and a list of
content blocks, rendered by marketing/page.html (it knows a handful of block
types: text, image, video, cards, form and so on). Pages with a "collection"
belong to a list, in file order (the Emunah Study episodes, say): the list's own
page shows them all, and each one links to its neighbours.
"""

from functools import cache

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render

from web.schemas import CollectionBlock, MarketingPage, TodayBlock, marketing_pages

from .common import Context
from .home_today import today_block

NAV = (
    ("Home", "/"),
    ("About", "/about/"),
    ("Sign Up", "/signup/"),
    ("Events", "/events/"),
    ("Donate", "/donate/"),
    ("Contact", "/contact/"),
)


def nav() -> tuple[tuple[str, str], ...]:
    """The footer's links (the top menu is web/views/menu.py). "Sign In" appears
    once Google sign-in is configured.

    It is the same link for everyone: the pages are cached and shared, so they
    cannot say who is signed in. /accounts/login/ sends a signed-in visitor on to
    their account page.
    """
    if settings.GOOGLE_LOGIN_ENABLED:
        return (*NAV, ("Sign In", settings.LOGIN_URL))
    return NAV


def chrome(request: HttpRequest) -> Context:
    """What marketing/base.html needs around any page's content."""
    return {
        "nav": nav(),
        "nav_current": request.path,
        "cdn_base_url": settings.CDN_BASE_URL,
    }


@cache
def collections() -> dict[str, list[MarketingPage]]:
    lists: dict[str, list[MarketingPage]] = {}
    for page in marketing_pages().values():
        if page.collection:
            lists.setdefault(page.collection, []).append(page)
    return lists


def base_context(
    request: HttpRequest, title: str, path: str, wide: bool = False
) -> Context:
    """What marketing/base.html needs, for pages that are not in pages.json."""
    return {
        "page": {"wide": wide},
        "page_title": f"{title} — Tanach Study",
        "canonical_url": f"{request.scheme}://{request.get_host()}{path}",
        "cdn_base_url": settings.CDN_BASE_URL,
        "nav": NAV,
        "nav_current": path,
    }


def marketing_page(request: HttpRequest, key: str) -> HttpResponse:
    page = marketing_pages().get(key)
    if page is None:
        raise Http404(key)
    siblings = collections().get(page.collection, [])
    i = siblings.index(page) if siblings else 0
    listed = next((b.name for b in page.blocks if isinstance(b, CollectionBlock)), None)
    context: Context = {}
    if any(isinstance(b, TodayBlock) for b in page.blocks):
        context["today"] = today_block()
    return render(
        request,
        "marketing/page.html",
        {
            **context,
            "page": page,
            "page_title": "Tanach Study"
            if page.path == "/"
            else f"{page.title} — Tanach Study",
            "canonical_url": f"{request.scheme}://{request.get_host()}{page.path}",
            "cdn_base_url": settings.CDN_BASE_URL,
            "nav": nav(),
            "nav_current": page.path,
            "listing": collections().get(listed, []) if listed else [],
            "prev": siblings[i - 1] if i else None,
            "next": siblings[i + 1] if i + 1 < len(siblings) else None,
        },
    )
