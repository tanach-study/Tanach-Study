"""The marketing pages (home, about, events, program landings and so on).

Every page is a template under ``web/templates/marketing/pages/`` and its
metadata (title, SEO tags, body classes, stylesheets) lives in
``web/data/marketing/pages.json``. ``tools/marketing/build_pages.py`` generates
both from the old Squarespace site.
"""

from django.conf import settings
from django.http import Http404
from django.shortcuts import render

from .common import load_data

# The nav item that gets aria-current for each page
NAV_CURRENT = {
    "home": "home",
    "about": "about",
    "signup": "signup",
    "events": "events",
    "donate": "donate",
    "contact": "contact",
}


def marketing_page(request, key):
    pages = load_data("marketing/pages.json")
    page = pages.get(key)
    if page is None:
        raise Http404(key)
    base = f"{request.scheme}://{request.get_host()}"
    context = {
        "page": page,
        "canonical_url": base + page["path"],
        "cdn_base_url": settings.CDN_BASE_URL,
        "nav_current": NAV_CURRENT.get(key.split("__")[0], ""),
    }
    return render(request, page["template"], context)
