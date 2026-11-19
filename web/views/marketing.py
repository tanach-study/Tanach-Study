"""The marketing pages: home, About, the program landings, Emunah Study and so on.

Each page is an entry in web/data/marketing/pages.json: a title and a list of
content blocks, rendered by marketing/page.html (it knows a handful of block
types: text, image, video, cards, form and so on). Pages with a "collection"
belong to a list, in file order (the Emunah Study episodes, say): the list's own
page shows them all, and each one links to its neighbours.
"""

from functools import cache

from django.conf import settings
from django.http import Http404
from django.shortcuts import render

from .common import load_data

NAV = (
    ("Home", "/"),
    ("About", "/about/"),
    ("Sign Up", "/signup/"),
    ("Events", "/events/"),
    ("Donate", "/donate/"),
    ("Contact", "/contact/"),
)


@cache
def collections():
    lists = {}
    for page in load_data("marketing/pages.json").values():
        if "collection" in page:
            lists.setdefault(page["collection"], []).append(page)
    return lists


def marketing_page(request, key):
    page = load_data("marketing/pages.json").get(key)
    if page is None:
        raise Http404(key)
    siblings = collections().get(page.get("collection"), [])
    i = siblings.index(page) if siblings else 0
    listed = next(
        (b["name"] for b in page["blocks"] if b["type"] == "collection"), None
    )
    return render(
        request,
        "marketing/page.html",
        {
            "page": page,
            "page_title": "Tanach Study"
            if page["path"] == "/"
            else f"{page['title']} — Tanach Study",
            "canonical_url": f"{request.scheme}://{request.get_host()}{page['path']}",
            "cdn_base_url": settings.CDN_BASE_URL,
            "nav": NAV,
            "nav_current": page["path"],
            "listing": collections().get(listed, []),
            "prev": siblings[i - 1] if i else None,
            "next": siblings[i + 1] if i + 1 < len(siblings) else None,
        },
    )


def robots_txt(request):
    noindex = request.get_host().split(":")[0].lower() in settings.NOINDEX_HOSTS
    return render(
        request, "marketing/robots.txt", {"noindex": noindex}, content_type="text/plain"
    )


def sitemap_xml(request):
    pages = load_data("marketing/pages.json").values()
    return render(
        request,
        "marketing/sitemap.xml",
        {"pages": pages},
        content_type="application/xml",
    )
