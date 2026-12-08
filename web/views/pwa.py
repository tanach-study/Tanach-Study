"""Install the site as an app: the web app manifest, the service worker and the
page it shows offline.

The worker (/sw.js, web/templates/web/pwa/sw.js) keeps the site's styles and
scripts and the offline page, and a copy of the public pages a visitor opened,
so the app opens without a connection. It never stores anything under
/accounts/ (personal), /admin/, the feeds or the API, nor audio (Range
requests) or other sites' files. It is served from the root so it may control
every page, and never cached long, so a new release reaches every visitor.
"""

import hashlib
from functools import cache
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static

from .common import Context
from .marketing import base_context

# The app icons of the logo package (web/static/web/brand/): the ת tile, and a
# full-bleed version with a safe zone that Android may crop to any shape
ICONS = (
    ("web/brand/android-chrome-192x192.png", "192x192", "any"),
    ("web/brand/android-chrome-512x512.png", "512x512", "any"),
    ("web/brand/maskable-icon-192x192.png", "192x192", "maskable"),
    ("web/brand/maskable-icon-512x512.png", "512x512", "maskable"),
)
THEME_COLOR = "#00748d"
BACKGROUND_COLOR = "#f6efe0"

# Files the worker stores when it installs (besides /offline/)
PRECACHE_STATIC = (
    "web/css/brand.css",
    "web/css/marketing.css",
    "web/css/site.css",
    "web/css/learner.css",
    "web/js/marketing.js",
    "web/js/site.js",
    "web/js/private.js",
    "web/js/progress.js",
    "web/js/pwa.js",
    "web/brand/logo-horizontal.svg",
    "web/brand/icon.svg",
    "web/brand/favicon.svg",
)

# Paths the worker leaves alone: personal, admin, machine-read, or itself
NEVER_CACHE_PREFIXES = (
    "/accounts/",
    "/admin/",
    "/feeds/",
    "/all/",
    "/api/",
    "/sw.js",
)


def _icons() -> list[dict[str, str]]:
    return [
        {"src": static(path), "sizes": sizes, "type": "image/png", "purpose": purpose}
        for path, sizes, purpose in ICONS
    ]


def manifest(request: HttpRequest) -> HttpResponse:
    """The web app manifest. With sign-in on, the installed app opens on Today
    (which sends a visitor who is not signed in to the sign-in page)."""
    signed_in_app = settings.GOOGLE_LOGIN_ENABLED
    data: dict[str, object] = {
        "id": "/",
        "name": "Tanach Study",
        "short_name": "Tanach Study",
        "description": (
            "Tanach Study is a modern, web based platform for the study of the "
            "24 books of Tanach"
        ),
        "start_url": "/accounts/today/?source=pwa" if signed_in_app else "/",
        "scope": "/",
        "background_color": BACKGROUND_COLOR,
        "theme_color": THEME_COLOR,
        "display": "standalone",
        "icons": _icons(),
    }
    if signed_in_app:
        data["shortcuts"] = [
            {"name": "Today", "url": "/accounts/today/?source=pwa"},
            {"name": "My learning", "url": "/accounts/me/?source=pwa"},
        ]
    return JsonResponse(data, content_type="application/manifest+json")


WORKER_TEMPLATE = Path(__file__).resolve().parent.parent / "templates/web/pwa/sw.js"


@cache
def worker_version() -> str:
    """Changes whenever the worker or a file it stores changes, so browsers
    install the new worker and drop the old caches."""
    digest = hashlib.sha256(WORKER_TEMPLATE.read_bytes())
    for name in PRECACHE_STATIC:
        found = finders.find(name)
        if isinstance(found, str):
            digest.update(Path(found).read_bytes())
    return digest.hexdigest()[:12]


def service_worker(request: HttpRequest) -> HttpResponse:
    precache = [static(name) for name in PRECACHE_STATIC]
    if settings.OFFLINE_DOWNLOADS_ENABLED:
        precache += ["/downloads/", static("web/js/offline.js")]
    context: Context = {
        "version": worker_version(),
        "precache": precache,
        "never": NEVER_CACHE_PREFIXES,
        "push_icon": static("web/brand/android-chrome-192x192.png"),
    }
    response = render(
        request, "web/pwa/sw.js", context, content_type="application/javascript"
    )
    # Browsers check for a new worker on every visit; never let a cache delay it
    response["Cache-Control"] = "no-cache, max-age=0"
    response["Service-Worker-Allowed"] = "/"
    return response


def offline(request: HttpRequest) -> HttpResponse:
    """What the installed app shows when there is no connection and the page
    was never opened before."""
    context = base_context(request, "You're offline", "/offline/")
    return render(request, "web/pwa/offline.html", context)


def downloads(request: HttpRequest) -> HttpResponse:
    """The classes downloaded on this device (spec 70). The list lives on the device
    (offline.js), so the page is the same for everyone and works offline."""
    if not settings.OFFLINE_DOWNLOADS_ENABLED:
        raise Http404
    context = base_context(request, "Downloads", "/downloads/")
    return render(request, "web/pwa/downloads.html", context)
