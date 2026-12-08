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
from django.utils.translation import gettext, gettext_noop

from web.i18n import english_path, localized
from web.schemas import CollectionBlock, MarketingPage, TodayBlock, marketing_pages

from .common import Context
from .front_door import today_block

# Marked for translation here, translated when a page is built (the language is
# the one the page's address asks for: web.middleware.UrlLanguageMiddleware)
NAV = (
    (gettext_noop("Home"), "/"),
    (gettext_noop("About"), "/about/"),
    (gettext_noop("Sign Up"), "/signup/"),
    (gettext_noop("Events"), "/events/"),
    (gettext_noop("Donate"), "/donate/"),
    (gettext_noop("Contact"), "/contact/"),
)


def _translated(
    items: tuple[tuple[str, str], ...],
) -> tuple[tuple[str, str], ...]:
    return tuple((gettext(label), url) for label, url in items)


def nav() -> tuple[tuple[str, str], ...]:
    """The menu, in the language of the page.

    Sign in is not here: it is in the top bar on every public page
    (web/views/front_door.py), the same link for everyone.
    """
    return _translated(NAV)


def chrome(request: HttpRequest) -> Context:
    """What marketing/base.html needs around any page's content."""
    return {
        "nav": nav(),
        "nav_current": english_path(request.path),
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
        "canonical_url": f"{request.scheme}://{request.get_host()}{localized(path)}",
        "cdn_base_url": settings.CDN_BASE_URL,
        "nav": _translated(NAV),
        "nav_current": path,
    }


def marketing_page(request: HttpRequest, key: str) -> HttpResponse:
    page = marketing_pages().get(key)
    if page is None:
        raise Http404(key)
    siblings = collections().get(page.collection, [])
    i = siblings.index(page) if siblings else 0
    listed = next((b.name for b in page.blocks if isinstance(b, CollectionBlock)), None)
    has_today = any(isinstance(b, TodayBlock) for b in page.blocks)
    return render(
        request,
        "marketing/page.html",
        {
            # The home page's Today block (None on every other page)
            "today": today_block() if has_today else None,
            "page": page,
            "page_title": "Tanach Study"
            if page.path == "/"
            else f"{page.title} — Tanach Study",
            "canonical_url": f"{request.scheme}://{request.get_host()}{localized(page.path)}",
            "cdn_base_url": settings.CDN_BASE_URL,
            # Layer 1 of WhatsApp: the button, on the sign-up page only
            "whatsapp_group_url": settings.WHATSAPP_GROUP_URL
            if page.path == "/signup/"
            else "",
            "nav": nav(),
            "nav_current": page.path,
            "listing": collections().get(listed, []) if listed else [],
            "prev": siblings[i - 1] if i else None,
            "next": siblings[i + 1] if i + 1 < len(siblings) else None,
        },
    )
