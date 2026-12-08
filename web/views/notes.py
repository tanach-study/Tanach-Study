"""A learner's notes and highlights on the text of a perek (spec 56).

The perek page is the same for everyone (it is cached); web/static/web/js/notes.js
asks these endpoints for the signed-in learner's notes after the page loads and
paints them. Everything here is under /accounts/, never cached, and a 404 while
NOTES_ENABLED is off.

* GET  /accounts/notes/?book=<sefer>&chapter=<n>      notes and highlights (JSON)
* POST /accounts/notes/                                add or change a note (JSON)
* POST /accounts/notes/<id>/delete/                    delete a note
* POST /accounts/notes/highlights/                     highlight a passage
* POST /accounts/notes/highlights/<id>/delete/         remove a highlight
* GET  /accounts/notes/all/                            every note, by sefer (page)
"""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseNotAllowed,
    JsonResponse,
)
from django.views.decorators.http import require_GET, require_POST
from pydantic import BaseModel, ConfigDict, Field

from tssite.core.paths import perek_path
from tssite.library.api import SEFER_NAMES
from tssite.progress.api import (
    COLOURS,
    MAX_NOTE_CHARS,
    NoteView,
    Passage,
    all_notes,
    book_for,
    delete_highlight,
    delete_note,
    highlights_for,
    notes_for,
    save_highlight,
    save_note,
)

from .common import Context
from .learner import render_learner
from .private import bad_request, json_login_required, parse_body, signed_in_user


def _require_notes() -> None:
    """A 404 while NOTES_ENABLED is off."""
    if not settings.NOTES_ENABLED:
        raise Http404


def _not_signed_in() -> JsonResponse:
    return JsonResponse({"error": "not signed in"}, status=401)


class PassageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    book: str = Field(min_length=1, max_length=64)
    chapter: int = Field(ge=1, le=200)
    verse_start: int = Field(ge=1, le=200)
    verse_end: int = Field(ge=1, le=200)
    word_start: int | None = Field(default=None, ge=0, le=999)
    word_end: int | None = Field(default=None, ge=0, le=999)

    def passage(self) -> Passage:
        return Passage(
            chapter=self.chapter,
            verse_start=self.verse_start,
            verse_end=self.verse_end,
            word_start=self.word_start,
            word_end=self.word_end,
        )


class NoteBody(PassageBody):
    id: int | None = Field(default=None, ge=1)
    body: str = Field(default="", max_length=MAX_NOTE_CHARS)
    recording: int | None = Field(default=None, ge=1)
    at_ms: int | None = Field(default=None, ge=0, le=12 * 60 * 60 * 1000)


class HighlightBody(PassageBody):
    colour: str = Field(default="yellow")


def _chapter(request: HttpRequest) -> int | None:
    raw = request.GET.get("chapter", "")
    return int(raw) if raw.isdecimal() and 0 < len(raw) <= 3 else None


def notes(request: HttpRequest) -> HttpResponse:
    _require_notes()
    return _notes(request)


@json_login_required
def _notes(request: HttpRequest, user: User) -> HttpResponse:
    """GET the learner's notes and highlights on one perek; POST a note."""
    if request.method == "GET":
        book = book_for(request.GET.get("book", ""))
        chapter = _chapter(request)
        if book is None or chapter is None:
            return bad_request("book and chapter are required")
        return JsonResponse(
            {
                "notes": [n.as_json() for n in notes_for(user, book, chapter)],
                "highlights": [
                    h.as_json() for h in highlights_for(user, book, chapter)
                ],
            }
        )
    if request.method != "POST":
        return HttpResponseNotAllowed(["GET", "POST"])
    body = parse_body(request, NoteBody)
    if body is None:
        return bad_request()
    book = book_for(body.book)
    if book is None:
        return JsonResponse({"error": "no such sefer"}, status=404)
    saved = save_note(
        user,
        book,
        body.passage(),
        body.body,
        note_id=body.id,
        recording_id=body.recording,
        at_ms=body.at_ms,
    )
    if saved is None:
        return bad_request("that note could not be saved")
    return JsonResponse(saved.as_json())


@require_POST
def note_delete(request: HttpRequest, note_id: int) -> HttpResponse:
    _require_notes()
    user = signed_in_user(request)
    if user is None:
        return _not_signed_in()
    if not delete_note(user, note_id):
        return JsonResponse({"error": "no such note"}, status=404)
    return JsonResponse({"deleted": note_id})


@require_POST
def highlight(request: HttpRequest) -> HttpResponse:
    _require_notes()
    return _highlight(request)


@json_login_required
def _highlight(request: HttpRequest, user: User) -> HttpResponse:
    body = parse_body(request, HighlightBody)
    if body is None or body.colour not in COLOURS:
        return bad_request()
    book = book_for(body.book)
    if book is None:
        return JsonResponse({"error": "no such sefer"}, status=404)
    saved = save_highlight(user, book, body.passage(), body.colour)
    if saved is None:
        return bad_request("that highlight could not be saved")
    return JsonResponse({"highlights": [h.as_json() for h in saved]})


@require_POST
def highlight_delete(request: HttpRequest, highlight_id: int) -> HttpResponse:
    _require_notes()
    user = signed_in_user(request)
    if user is None:
        return _not_signed_in()
    if not delete_highlight(user, highlight_id):
        return JsonResponse({"error": "no such highlight"}, status=404)
    return JsonResponse({"deleted": highlight_id})


def passage_label(note: NoteView) -> str:
    """'6:11' or '6:10–11'."""
    if note.verse_start == note.verse_end:
        return f"{note.chapter}:{note.verse_start}"
    return f"{note.chapter}:{note.verse_start}–{note.verse_end}"


def note_context(note: NoteView) -> Context:
    address = perek_path(note.sefer, str(note.chapter))
    play = ""
    if note.recording_id is not None and note.at_seconds is not None:
        play = f"{address}?recording={note.recording_id}&at={note.at_seconds}#listen"
    return {
        "note": note,
        "label": passage_label(note),
        "url": f"{address}#v{note.verse_start}",
        "play_url": play,
        "at": _clock(note.at_seconds) if note.at_seconds is not None else "",
    }


def _clock(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def all_notes_page(request: HttpRequest) -> HttpResponse:
    _require_notes()
    return _all_notes_page(request)


@login_required
@require_GET
def _all_notes_page(request: HttpRequest) -> HttpResponse:
    """Every note the learner has written, by sefer in Tanach order."""
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    books = [
        {
            "title": book.title,
            "sefer": book.sefer,
            "notes": [note_context(n) for n in book.notes],
            "perakim": sorted({n.chapter for n in book.notes}),
            "hebrew": SEFER_NAMES.get(book.sefer, ""),
        }
        for book in all_notes(user)
    ]
    context: Context = {
        "page_title": "My notes",
        "books": books,
        "print_enabled": settings.PRINT_CENTER_ENABLED,
    }
    return render_learner(request, "accounts/notes.html", context, "me")
