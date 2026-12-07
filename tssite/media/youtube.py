"""Tanach Study's YouTube channel, read into `Video` rows.

The network sits behind the `VideoSource` protocol, so tests and CI use a
fake and never need an API key. Two real sources exist:

* `ApiSource`, the YouTube Data API v3 (needs `YOUTUBE_API_KEY`). It reads the
  channel's uploads playlist and every playlist, in batches of 50, and counts
  the quota units it spends (the full channel is about 170 of the 10,000 a day).
* `ExportSource`, a `yt-dlp` JSON export of the channel (what the planning
  work used), for a first import without a key.

`sync_videos` only ever adds and updates. A video that has disappeared from the
channel is marked not embeddable, never deleted, so its links survive.
"""

import datetime
import json
import math
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import urllib3
from django.utils import timezone

from tssite.media.models import Video

API = "https://www.googleapis.com/youtube/v3"
BATCH = 50
DAILY_QUOTA = 10_000
# The most the whole channel may cost in one sync (spec 20)
QUOTA_BUDGET = 200

_DURATION = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


@dataclass(frozen=True)
class RemoteVideo:
    youtube_id: str
    title: str
    description: str = ""
    published_at: datetime.datetime | None = None
    duration_seconds: int | None = None
    channel: str = ""
    embeddable: bool = True
    playlist_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RemotePlaylist:
    playlist_id: str
    title: str
    video_ids: tuple[str, ...]


class VideoSource(Protocol):
    """Where the videos come from, and what asking cost."""

    quota_used: int

    def videos(self) -> Sequence[RemoteVideo]: ...


class Fetch(Protocol):
    def __call__(self, url: str) -> dict[str, object]: ...


def estimate_quota(video_count: int, playlist_sizes: Iterable[int]) -> int:
    """The quota units a full read costs: pages of the uploads playlist, one
    `videos.list` call per 50 videos, the playlists list, and the pages of each
    playlist (one call each, at least)."""
    pages = math.ceil(video_count / BATCH)
    sizes = list(playlist_sizes)
    playlist_pages = sum(max(1, math.ceil(size / BATCH)) for size in sizes)
    playlists_list = max(1, math.ceil(len(sizes) / BATCH))
    return pages + pages + playlists_list + playlist_pages


def parse_duration(value: str) -> int | None:
    """ISO 8601 (`PT1H2M3S`) to seconds."""
    match = _DURATION.match(value)
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _items(payload: dict[str, object]) -> list[dict[str, object]]:
    raw = payload.get("items")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _when(value: object) -> datetime.datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class ApiSource:
    """The YouTube Data API v3. Every request is one quota unit for the calls
    used here (`playlistItems.list`, `playlists.list`, `videos.list`)."""

    api_key: str
    channel_id: str
    fetch: Fetch
    quota_used: int = 0
    playlists: list[RemotePlaylist] = field(default_factory=list)

    def _get(self, resource: str, **params: str) -> dict[str, object]:
        query = "&".join(f"{key}={value}" for key, value in params.items())
        self.quota_used += 1
        return self.fetch(f"{API}/{resource}?{query}&key={self.api_key}")

    def _playlist_items(self, playlist_id: str) -> list[str]:
        ids: list[str] = []
        token = ""
        while True:
            extra = {"pageToken": token} if token else {}
            payload = self._get(
                "playlistItems",
                part="contentDetails",
                playlistId=playlist_id,
                maxResults=str(BATCH),
                **extra,
            )
            for item in _items(payload):
                video_id = _text(_dict(item.get("contentDetails")).get("videoId"))
                if video_id:
                    ids.append(video_id)
            token = _text(payload.get("nextPageToken"))
            if not token:
                return ids

    def _playlists(self) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        token = ""
        while True:
            extra = {"pageToken": token} if token else {}
            payload = self._get(
                "playlists",
                part="snippet",
                channelId=self.channel_id,
                maxResults=str(BATCH),
                **extra,
            )
            for item in _items(payload):
                found.append(
                    (
                        _text(item.get("id")),
                        _text(_dict(item.get("snippet")).get("title")),
                    )
                )
            token = _text(payload.get("nextPageToken"))
            if not token:
                return found

    def videos(self) -> list[RemoteVideo]:
        # The uploads playlist of channel UCxxxx is UUxxxx
        uploads = "UU" + self.channel_id[2:]
        ids = self._playlist_items(uploads)
        membership: dict[str, list[str]] = {}
        self.playlists = []
        for playlist_id, title in self._playlists():
            members = self._playlist_items(playlist_id)
            self.playlists.append(RemotePlaylist(playlist_id, title, tuple(members)))
            for video_id in members:
                membership.setdefault(video_id, []).append(playlist_id)
        found: list[RemoteVideo] = []
        for start in range(0, len(ids), BATCH):
            payload = self._get(
                "videos",
                part="snippet,contentDetails,status",
                id=",".join(ids[start : start + BATCH]),
            )
            for item in _items(payload):
                snippet = _dict(item.get("snippet"))
                status = _dict(item.get("status"))
                video_id = _text(item.get("id"))
                found.append(
                    RemoteVideo(
                        youtube_id=video_id,
                        title=_text(snippet.get("title")),
                        description=_text(snippet.get("description")),
                        published_at=_when(snippet.get("publishedAt")),
                        duration_seconds=parse_duration(
                            _text(_dict(item.get("contentDetails")).get("duration"))
                        ),
                        channel=_text(snippet.get("channelTitle")),
                        embeddable=status.get("embeddable") is not False,
                        playlist_ids=tuple(membership.get(video_id, [])),
                    )
                )
        return found


def http_fetch(url: str) -> dict[str, object]:
    """The real GET (urllib3). Not used in tests."""
    response = urllib3.PoolManager().request("GET", url, timeout=20.0)
    if response.status != 200:
        raise RuntimeError(
            f"YouTube answered {response.status} for {url.split('?')[0]}"
        )
    payload = json.loads(response.data)
    return payload if isinstance(payload, dict) else {}


@dataclass
class ExportSource:
    """A `yt-dlp --flat-playlist -J` export of the channel's videos page."""

    path: Path
    channel: str = "Tanach Study"
    quota_used: int = 0

    def videos(self) -> list[RemoteVideo]:
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        entries = payload.get("entries", []) if isinstance(payload, dict) else payload
        found: list[RemoteVideo] = []
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict):
                continue
            video_id = _text(entry.get("id"))
            duration = entry.get("duration")
            if video_id:
                found.append(
                    RemoteVideo(
                        youtube_id=video_id,
                        title=_text(entry.get("title")),
                        description=_text(entry.get("description")),
                        duration_seconds=int(duration)
                        if isinstance(duration, int | float)
                        else None,
                        channel=self.channel,
                    )
                )
        return found


@dataclass(frozen=True)
class SyncReport:
    created: int
    updated: int
    gone: int
    quota_used: int

    def line(self) -> str:
        return (
            f"{self.created} new, {self.updated} updated, {self.gone} no longer on"
            f" the channel (marked not embeddable); {self.quota_used} quota units"
        )


def sync_videos(
    source: VideoSource, *, now: datetime.datetime | None = None
) -> SyncReport:
    """Upsert every video the source returns. Idempotent."""
    stamp = now or timezone.now()
    remote = list(source.videos())
    existing = {video.youtube_id: video for video in Video.objects.all()}
    created = updated = 0
    for item in remote:
        fields: dict[str, object] = {
            "title": item.title,
            "description": item.description,
            "duration_seconds": item.duration_seconds,
            "channel": item.channel,
            "embeddable": item.embeddable,
            "last_synced_at": stamp,
        }
        if item.published_at is not None:
            fields["published_at"] = item.published_at
        if item.playlist_ids:
            fields["playlist_ids"] = list(item.playlist_ids)
        video = existing.get(item.youtube_id)
        if video is None:
            Video.objects.create(youtube_id=item.youtube_id, **fields)
            created += 1
            continue
        changed = [
            name
            for name, value in fields.items()
            if name != "last_synced_at" and getattr(video, name) != value
        ]
        if changed:
            updated += 1
        for name, value in fields.items():
            setattr(video, name, value)
        video.save()
    seen = {item.youtube_id for item in remote}
    gone = 0
    if remote:
        gone = (
            Video.objects.filter(embeddable=True)
            .exclude(youtube_id__in=seen)
            .update(embeddable=False)
        )
    return SyncReport(created, updated, gone, source.quota_used)


def iter_ids(videos: Iterable[RemoteVideo]) -> Iterator[str]:
    for video in videos:
        yield video.youtube_id


def youtube_id_of(url: str) -> str:
    """The video id in a watch, embed or youtu.be link ("" when there is none)."""
    match = re.search(r"(?:v=|/embed/|youtu\.be/|/shorts/)([A-Za-z0-9_-]{6,})", url)
    return match.group(1) if match else ""
