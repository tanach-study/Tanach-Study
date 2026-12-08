"""Playlists: a learner's own podcast (spec 58, J8), under /accounts/playlists/.

Make a playlist, add classes (search on the playlist page), put them in order
(up/down buttons, or drag with playlist.js), pace it N a learning day from a
date, and subscribe in any podcast app with the private feed link. Private
pages (AccountsMiddleware: no-store), 404 while PLAYLISTS_ENABLED is off.
"""

import datetime
import json

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from tssite.catalog.api import lesson_label, lessons_by_id, search
from tssite.progress.api import (
    MAX_PACE,
    Playlist,
    PlaylistFull,
    add_recording,
    create_playlist,
    due_items,
    items_of,
    move_item,
    new_feed_token,
    next_release,
    playlist_of,
    playlists_for,
    remove_item,
    reorder,
    update_playlist,
)

from .common import Context
from .learner import render_learner
from .private import signed_in_user

SEARCH_RESULTS = 15


def _user(request: HttpRequest) -> User | HttpResponse:
    if not settings.PLAYLISTS_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        return redirect_to_login(request.get_full_path())
    return user


def _own(user: User, playlist_id: int) -> Playlist:
    playlist = playlist_of(user, playlist_id)
    if playlist is None:
        raise Http404
    return playlist


def feed_url(playlist: Playlist) -> str:
    return f"{settings.CONNECTOR_SITE_URL}/feeds/podcast/playlist/{playlist.feed_token}"


@require_http_methods(["GET", "POST"])
def index(request: HttpRequest) -> HttpResponse:
    user = _user(request)
    if isinstance(user, HttpResponse):
        return user
    error = ""
    if request.method == "POST":
        try:
            playlist = create_playlist(user, request.POST.get("title", ""))
        except PlaylistFull:
            error = "You have the most playlists we keep. Delete one to make another."
        else:
            return redirect(f"/accounts/playlists/{playlist.id}/")
    context: Context = {
        "page_title": "Playlists",
        "playlists": [(p, p.items.count()) for p in playlists_for(user)],
        "error": error,
    }
    return render_learner(
        request, "learner/playlists.html", context, "me", status=400 if error else 200
    )


def _int(value: str | None) -> int | None:
    try:
        return int(value or "")
    except ValueError:
        return None


def _apply(playlist: Playlist, post: dict[str, str]) -> str:
    """Do one action from the playlist page; a note to show, or ""."""
    action = post.get("action", "")
    item = _int(post.get("item"))
    if action == "add":
        recording = _int(post.get("recording"))
        try:
            added = add_recording(playlist, recording) if recording else None
        except PlaylistFull:
            return "full"
        return "added" if added else "already"
    if action == "remove" and item:
        remove_item(playlist, item)
        return "removed"
    if action in ("up", "down") and item:
        move_item(playlist, item, -1 if action == "up" else 1)
        return ""
    if action == "settings":
        pace = _int(post.get("pace")) if post.get("paced") else None
        try:
            start = datetime.date.fromisoformat(post.get("start", "")) if pace else None
        except ValueError:
            start = None
        update_playlist(
            playlist,
            title=post.get("title", ""),
            description=post.get("description", ""),
            pace_per_day=pace,
            start_date=start,
        )
        return "saved"
    if action == "token":
        new_feed_token(playlist)
        return "token"
    return ""


NOTES = {
    "added": "Added at the end.",
    "already": "That class is already in this playlist.",
    "removed": "Removed.",
    "saved": "Saved.",
    "token": "New feed link made. The old one no longer works: subscribe again with this one.",
    "full": "This playlist has the most classes we keep.",
}


@require_http_methods(["GET", "POST"])
def detail(request: HttpRequest, playlist_id: int) -> HttpResponse:
    user = _user(request)
    if isinstance(user, HttpResponse):
        return user
    playlist = _own(user, playlist_id)
    if request.method == "POST":
        if request.POST.get("action") == "delete":
            playlist.delete()
            return redirect("/accounts/playlists/")
        note = _apply(playlist, {k: str(v) for k, v in request.POST.items()})
        anchor = (
            "#items" if request.POST.get("action") in ("up", "down", "remove") else ""
        )
        return redirect(f"/accounts/playlists/{playlist.id}/?note={note}{anchor}")
    now = timezone.now()
    items = items_of(playlist)
    lessons = lessons_by_id(i.recording_id for i in items)
    due = {d.item.id for d in due_items(playlist, now)}
    rows = [
        {
            "item": item,
            "label": lesson_label(lessons[item.recording_id])
            if item.recording_id in lessons
            else f"#{item.recording_id}",
            "teacher": str(lessons[item.recording_id].teacher or "")
            if item.recording_id in lessons
            else "",
            "url": lessons[item.recording_id].get_location()
            if item.recording_id in lessons
            else "",
            "released": item.id in due,
        }
        for item in items
    ]
    query = request.GET.get("q", "").strip()[:100]
    in_list = {i.recording_id for i in items}
    results = (
        [
            {
                "id": h.lesson.id,
                "label": h.label,
                "teacher": h.teacher,
                "added": h.lesson.id in in_list,
            }
            for h in search.class_hits(query, limit=SEARCH_RESULTS)
        ]
        if query
        else []
    )
    context: Context = {
        "page_title": playlist.title,
        "playlist": playlist,
        "rows": rows,
        "released": len(due),
        "next_release": next_release(playlist, now),
        "feed_url": feed_url(playlist),
        "query": query,
        "results": results,
        "note": NOTES.get(request.GET.get("note", ""), ""),
        "paces": range(1, MAX_PACE + 1),
        "today": timezone.localdate().isoformat(),
    }
    return render_learner(request, "learner/playlist.html", context, "me")


@require_POST
def reorder_items(request: HttpRequest, playlist_id: int) -> HttpResponse:
    """POST {"items": [ids in the new order]} from playlist.js (drag and drop)."""
    user = _user(request)
    if isinstance(user, HttpResponse):
        return JsonResponse({"error": "not signed in"}, status=401)
    playlist = _own(user, playlist_id)
    try:
        body = json.loads(request.body or b"{}")
        ids = [int(i) for i in body.get("items", [])]
    except (ValueError, TypeError, AttributeError):
        return JsonResponse({"error": "invalid request"}, status=400)
    if not reorder(playlist, ids):
        return JsonResponse({"error": "the list changed; reload"}, status=409)
    return JsonResponse({"ok": True})
