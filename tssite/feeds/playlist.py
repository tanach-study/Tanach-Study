"""A learner's playlist as a private podcast (spec 58, J8).

/feeds/podcast/playlist/<token>: the token is the secret (the learner can
replace it), a wrong one is a 404, and the answer is never cached (`private,
no-store`; it is not under /accounts/, so CloudFront needs a no-cache behaviour
for /feeds/podcast/playlist/*, D-13). A paced playlist shows only what is due
by the owner's today (no new episode on שבת or a holiday); episode GUIDs are
stable per (playlist, recording), so podcast apps never see a repeat. Titles
keep English first and Hebrew in parentheses, for podcast apps. 404 while
PLAYLISTS_ENABLED is off.
"""

import datetime
import uuid
from dataclasses import dataclass

from django.conf import settings
from django.contrib.syndication.views import Feed
from django.http import Http404, HttpRequest, HttpResponse
from django.views.decorators.http import require_GET

from tssite.catalog.api import Lesson, lesson_label, lessons_by_id
from tssite.core.files import cdn_url
from tssite.feeds.itunes import iTunesFeed
from tssite.feeds.podcast import SITE
from tssite.library.api import perek_name
from tssite.media.api import MediaStatus
from tssite.progress.api import Playlist, due_items


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return datetime.datetime.now(datetime.UTC)


@dataclass(frozen=True)
class Episode:
    lesson: Lesson
    released: datetime.datetime


def episodes(playlist: Playlist, now: datetime.datetime) -> list[Episode]:
    """What is due, newest first, with playable audio only."""
    due = due_items(playlist, now)
    by_id = lessons_by_id(d.item.recording_id for d in due)
    out: list[Episode] = []
    for d in due:
        lesson = by_id.get(d.item.recording_id)
        if (
            lesson is None
            or not lesson.audio
            or d.item.recording.media_status == MediaStatus.BROKEN
        ):
            continue
        out.append(Episode(lesson, d.released))
    return sorted(out, key=lambda e: e.released, reverse=True)


class PlaylistPodcastFeed(Feed[Episode, Playlist]):
    feed_type = iTunesFeed
    language = "en-us"
    author_name = "Tanach Study"
    author_email = "info@tanachstudy.com"

    def get_object(
        self, request: HttpRequest, *args: object, **kwargs: object
    ) -> Playlist:
        token = kwargs.get("token")
        if not settings.PLAYLISTS_ENABLED or not isinstance(token, uuid.UUID):
            raise Http404
        playlist = (
            Playlist.objects.select_related("user").filter(feed_token=token).first()
        )
        if playlist is None or not playlist.user.is_active:
            raise Http404
        return playlist

    def title(self, obj: Playlist) -> str:
        return f"Tanach Study: {obj.title}"

    def link(self, obj: Playlist) -> str:
        return f"{SITE}/accounts/playlists/{obj.id}/"

    def description(self, obj: Playlist) -> str:
        return obj.description or "My own Tanach Study playlist."

    def subtitle(self, obj: Playlist) -> str:
        return obj.title

    def feed_extra_kwargs(self, obj: Playlist) -> dict[str, object]:
        return {
            "itunes_image_url": cdn_url("assets/images/ts-podcast.jpg"),
            "itunes_explicit": False,
            "itunes_categories": (("Religion & Spirituality", "Judaism"),),
        }

    def items(self, obj: Playlist) -> list[Episode]:
        return episodes(obj, _now())

    def item_title(self, item: Episode) -> str:
        lesson = item.lesson
        hebrew = (
            ""
            if lesson.division in ("talmud", "mishna")
            else perek_name(lesson.section, lesson.unit)
        )
        # Several teachers on one perek is the point of a playlist: name them
        title = lesson_label(lesson)
        if lesson.teacher:
            title = f"{title} · {lesson.teacher}"
        return f"{title} ({hebrew})" if hebrew else title

    def item_description(self, item: Episode) -> str:
        teacher = f"Taught by {item.lesson.teacher}" if item.lesson.teacher else ""
        return "<br />".join(x for x in (str(item.lesson), teacher) if x)

    def item_link(self, item: Episode) -> str:
        return f"{SITE}{item.lesson.get_location()}"

    def item_guid(self, item: Episode) -> str:
        # Stable per recording in this feed (the feed is per playlist)
        return f"urn:tanachstudy:playlist-item:{item.lesson.id}"

    item_guid_is_permalink = False

    def item_pubdate(self, item: Episode) -> datetime.datetime:
        return item.released

    def item_author_name(self, item: Episode) -> str:
        return str(item.lesson.teacher) if item.lesson.teacher else "Tanach Study"

    def item_enclosure_url(self, item: Episode) -> str:
        return cdn_url(item.lesson.audio.name)

    def item_enclosure_length(self, item: Episode) -> int:
        return item.lesson.audio_bytes or 0

    item_enclosure_mime_type = "audio/mpeg"


_feed = PlaylistPodcastFeed()


@require_GET
def playlist_feed(request: HttpRequest, token: uuid.UUID) -> HttpResponse:
    response = _feed(request, token=token)
    response["Cache-Control"] = "private, no-store"
    response["X-Robots-Tag"] = "noindex"
    return response
