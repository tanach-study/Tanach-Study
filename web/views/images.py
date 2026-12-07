"""Image credits: who made each picture shown on the site, and under what licence.

CC BY and CC BY-SA require the author, the licence and a link to be given, and
this page is the full list (each picture also carries its own credit line).
Built from approved pictures only and the same for every visitor, so the CDN
may cache it.
"""

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render

from tssite.core.paths import perek_path
from tssite.images.api import credit_entries
from web.i18n import book_name_in_language

from .marketing import base_context


def credits(request: HttpRequest) -> HttpResponse:
    if not settings.SEE_IT_ENABLED:
        raise Http404
    entries = credit_entries(three_d=settings.THREE_D_ENABLED)
    context = base_context(request, "Image credits", "/credits/images/")
    context["entries"] = [
        {
            "entry": entry,
            "places": [
                {
                    "label": f"{book_name_in_language(place.book_slug, place.book_title)} {place.verses}",
                    "url": perek_path(place.book_slug, str(place.chapter)),
                }
                for place in entry.places
            ],
        }
        for entry in entries
    ]
    context["count"] = len(entries)
    return render(request, "web/images/credits.html", context)
