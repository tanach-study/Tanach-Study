"""Own-pace tracks: pick a sefer, a masechet of Mishna or a run of dapim, and learn
it in order with no dates (/accounts/tracks/).

Plain HTML forms that post back and redirect, so they work without script. All
under /accounts/, so never cached (see web/views/private.py).
"""

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseRedirect,
)
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from tssite.library.api import Book
from tssite.progress.api import (
    book_classes,
    mark_next_learned,
    start_track,
    stop_track,
    trackable_books,
    tracks_for,
)

from .marketing import chrome
from .private import local_day


def _user(request: HttpRequest) -> User:
    user = request.user
    if not isinstance(user, User):
        raise PermissionDenied
    return user


def _int(value: str | None) -> int | None:
    return int(value) if value is not None and value.isdigit() else None


def _back(request: HttpRequest) -> HttpResponseRedirect:
    """Back to the page the form was on: Today or the tracks page."""
    target = request.POST.get("next", "")
    allowed = {reverse("account_today"), reverse("account_tracks")}
    return HttpResponseRedirect(
        target if target in allowed else reverse("account_tracks")
    )


@login_required
@require_GET
def tracks(request: HttpRequest) -> HttpResponse:
    user = _user(request)
    context = chrome(request)
    context.update(
        {
            "page_title": "Learn at your own pace — Tanach Study",
            "tracks": tracks_for(user),
            "books": trackable_books(),
        }
    )
    return render(request, "accounts/tracks.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def new_track(request: HttpRequest) -> HttpResponse:
    """GET ?book=ID: confirm the book (and, for a masechet of the Talmud, choose
    the dapim). POST: start the track."""
    user = _user(request)
    source = request.POST if request.method == "POST" else request.GET
    book_id = _int(source.get("book"))
    book = (
        Book.objects.filter(pk=book_id).select_related("group").first()
        if book_id is not None
        else None
    )
    if book is None:
        raise Http404("No such sefer or masechet")
    classes = book_classes(book)
    if not classes:
        raise Http404("Nothing to learn in it yet")
    talmud = book.group.corpus_id == "talmud"
    if request.method == "POST":
        first = _int(request.POST.get("first")) if talmud else None
        last = _int(request.POST.get("last")) if talmud else None
        whole = (
            first is None
            or last is None
            or (first == classes[0].unit_id and last == classes[-1].unit_id)
        )
        track = start_track(
            user,
            book.pk,
            timezone.now(),
            None if whole else first,
            None if whole else last,
        )
        if track is None:
            return HttpResponseBadRequest("Could not start that track")
        return HttpResponseRedirect(reverse("account_tracks"))
    context = chrome(request)
    context.update(
        {
            "page_title": "Start a track — Tanach Study",
            "book": book,
            "book_title": book.title or book.name or book.slug,
            "classes": classes,
            "talmud": talmud,
        }
    )
    return render(request, "accounts/track_new.html", context)


@login_required
@require_POST
def track_learned(request: HttpRequest, track_id: int) -> HttpResponse:
    """Mark the track's next class learned."""
    user = _user(request)
    now = timezone.now()
    if mark_next_learned(user, track_id, local_day(None, now), now) is None:
        raise Http404("No such track")
    return _back(request)


@login_required
@require_POST
def track_stop(request: HttpRequest, track_id: int) -> HttpResponse:
    user = _user(request)
    if not stop_track(user, track_id):
        raise Http404("No such track")
    return _back(request)
