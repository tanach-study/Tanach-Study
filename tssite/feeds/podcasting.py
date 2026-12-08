"""Podcasting 2.0 tags for the podcast feeds (spec 49, J38d): `podcast:transcript`
(the WebVTT captions) and `podcast:chapters` (JSON chapters) on an episode
whose transcript or chapters are published, and the published note sheet in
its description. Off unless PODCAST_CHAPTERS_ENABLED is on. A feed with nothing
published comes out byte for byte as before: no namespace and no new tags."""

import html

from django.conf import settings

from tssite.catalog.api import Lesson
from tssite.transcripts.api import FeedExtras, feed_extras

SITE = "https://www.tanachstudy.com"


def extras_for(items: list[Lesson]) -> dict[int, FeedExtras]:
    if not settings.PODCAST_CHAPTERS_ENABLED:
        return {}
    return feed_extras([item.id for item in items])


def item_kwargs(extras: FeedExtras | None, recording_id: int) -> dict[str, object]:
    if extras is None:
        return {}
    kwargs: dict[str, object] = {}
    # The captions are served only with the live player's setting on
    if extras.transcript and settings.TRANSCRIPT_PLAYER_ENABLED:
        kwargs["podcast_transcript"] = f"{SITE}/transcripts/{recording_id}.vtt"
    if extras.chapters:
        kwargs["podcast_chapters"] = f"{SITE}/transcripts/{recording_id}/chapters.json"
    return kwargs


def note_html(extras: FeedExtras | None) -> str:
    """The note sheet as description lines, or ""."""
    if extras is None or not extras.note:
        return ""
    lines = [html.escape(line) for line in extras.note.splitlines() if line.strip()]
    return "<br />".join(["<b>Notes</b>", *lines])
