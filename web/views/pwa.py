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
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static

from .common import Context
from .marketing import base_context

ICON_SIZES = (48, 72, 96, 144, 192, 256, 384, 512)

# Files the worker stores when it installs (besides /offline/)
PRECACHE_STATIC = (
    "web/css/marketing.css",
    "web/css/site.css",
    "web/css/learner.css",
    "web/js/marketing.js",
    "web/js/site.js",
    "web/js/private.js",
    "web/js/progress.js",
    "web/js/pwa.js",
    "web/icons/icon-192x192.png",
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
        {
            "src": static(f"web/icons/icon-{size}x{size}.png"),
            "sizes": f"{size}x{size}",
            "type": "image/png",
        }
        for size in ICON_SIZES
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
        "background_color": "#ffffff",
        "theme_color": "#009fc1",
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
    context: Context = {
        "version": worker_version(),
        "precache": [static(name) for name in PRECACHE_STATIC],
        "never": NEVER_CACHE_PREFIXES,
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
