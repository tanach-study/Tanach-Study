"""The video library (/videos/) and the events and siyumim page (/videos/events/).

Both show only confirmed, embeddable videos, the same for everyone, so they are
cached like the other public pages. Nothing is requested from YouTube until a
learner presses play (see partials/watch_tab.html).
"""

from django.http import HttpRequest, HttpResponse

from tssite.media.api import event_groups, library_groups

from .common import render_page


def library(request: HttpRequest) -> HttpResponse:
    groups = library_groups()
    return render_page(
        request,
        "web/videos/library.html",
        {
            "page_title": "Videos",
            "groups": groups,
            "total": sum(len(group.videos) for group in groups),
        },
    )


def events(request: HttpRequest) -> HttpResponse:
    groups = event_groups()
    return render_page(
        request,
        "web/videos/events.html",
        {
            "page_title": "Events and siyumim",
            "groups": groups,
            "total": sum(len(group.videos) for group in groups),
        },
    )
