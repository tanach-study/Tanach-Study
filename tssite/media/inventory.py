"""A fresh count of the recordings library's media: what is unlabeled, what is
unused and what lives on YouTube. Read-only: nothing here writes to the database
or to S3.

* An **unlabeled MP3** is a recording that has an MP3 (an uploaded file or an
  `audio_url`) but no teacher or no date, so a page or a feed cannot say who
  taught it or when.
* An **unused MP3** is a file in the bucket that no recording points to: not as
  `Recording.audio`, not as `Recording.audio_url`, not as `TeamimReading.audio`.
  This needs a listing of the bucket (a file of keys, or S3 itself).
* A **YouTube video** is a recording whose `video_url` is a YouTube address.
"""

import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from urllib.parse import parse_qs, unquote, urlparse

from django.conf import settings

from tssite.media.models import Recording, TeamimReading

MP3_SUFFIX = ".mp3"
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
YOUTUBE_SHORT_HOSTS = {"youtu.be", "www.youtu.be"}
YOUTUBE_NOCOOKIE_HOSTS = {"youtube-nocookie.com", "www.youtube-nocookie.com"}
_VIDEO_ID_LENGTH = 11


def storage_key(value: str | None) -> str | None:
    """The bucket key a stored file name or media address points to, or None.

    `archives/Torah/x.mp3`, `/archives/Torah/x.mp3` and
    `https://cdn.tanachstudy.com/archives/Torah/x.mp3` are the same file. An
    address on another host is not in our bucket, so it is None.
    """
    if not value:
        return None
    value = value.strip()
    if value.startswith(("http://", "https://")):
        base = urlparse(settings.CDN_BASE_URL)
        parsed = urlparse(value)
        if parsed.netloc.lower() != base.netloc.lower():
            return None
        path = parsed.path
        prefix = base.path.rstrip("/")
        if prefix and path.startswith(prefix + "/"):
            path = path[len(prefix) :]
    else:
        path = value
    return unquote(path).lstrip("/") or None


def youtube_video_id(url: str | None) -> str | None:
    """The 11-character id of a YouTube watch, share, embed or shorts link."""
    if not url:
        return None
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    candidate: str | None = None
    if host in YOUTUBE_SHORT_HOSTS:
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in YOUTUBE_HOSTS | YOUTUBE_NOCOOKIE_HOSTS:
        parts = [p for p in parsed.path.split("/") if p]
        if parts and parts[0] in {"embed", "shorts", "live", "v"} and len(parts) > 1:
            candidate = parts[1]
        else:
            values = parse_qs(parsed.query).get("v")
            candidate = values[0] if values else None
    if candidate and len(candidate) == _VIDEO_ID_LENGTH:
        return candidate
    return None


def is_youtube_host(url: str | None) -> bool:
    host = (urlparse((url or "").strip()).hostname or "").lower()
    return host in YOUTUBE_HOSTS | YOUTUBE_SHORT_HOSTS | YOUTUBE_NOCOOKIE_HOSTS


@dataclass(frozen=True)
class UnlabeledMp3:
    recording_id: int
    where: str  # "corpus/book/unit/part", from the library
    audio: str
    missing: tuple[str, ...]  # "teacher", "date"


@dataclass(frozen=True)
class YoutubeVideo:
    video_id: str
    recording_ids: tuple[int, ...]
    has_audio: bool


@dataclass
class YoutubeSummary:
    recordings_with_video: int = 0
    youtube_recordings: int = 0
    distinct_videos: int = 0
    shared_videos: int = 0  # ids used by more than one recording
    unparsable_youtube_urls: list[tuple[int, str]] = field(default_factory=list)
    other_video_urls: int = 0
    youtube_without_audio: int = 0
    videos: list[YoutubeVideo] = field(default_factory=list)


@dataclass
class Inventory:
    recordings: int
    recordings_with_mp3: int
    unlabeled: list[UnlabeledMp3]
    referenced_mp3s: int
    bucket_mp3s: int | None  # None: no bucket listing was given
    unused: list[str] | None
    youtube: YoutubeSummary

    def as_dict(self) -> dict[str, object]:
        return {
            "recordings": self.recordings,
            "recordings_with_mp3": self.recordings_with_mp3,
            "unlabeled_mp3s": len(self.unlabeled),
            "unlabeled_by_reason": self.unlabeled_by_reason(),
            "referenced_mp3s": self.referenced_mp3s,
            "bucket_mp3s": self.bucket_mp3s,
            "unused_mp3s": None if self.unused is None else len(self.unused),
            "youtube_videos": self.youtube.distinct_videos,
            "youtube": asdict(self.youtube),
            "unlabeled": [asdict(u) for u in self.unlabeled],
            "unused": self.unused,
        }

    def unlabeled_by_reason(self) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for item in self.unlabeled:
            counts["+".join(item.missing)] += 1
        return dict(sorted(counts.items()))

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2, ensure_ascii=False)


def _is_mp3(key: str) -> bool:
    return key.lower().endswith(MP3_SUFFIX)


def _where(recording: Recording) -> str:
    part = recording.part
    unit = part.unit
    book = unit.book
    return "/".join(
        s for s in (book.group.corpus_id, book.slug, unit.slug, part.slug) if s
    )


def bucket_keys_from_lines(lines: Iterable[str]) -> list[str]:
    """Keys from a file with one key per line.

    Also accepts the lines of `aws s3 ls --recursive` (date, time, size, key) so
    a listing can be saved straight to a file.
    """
    keys: list[str] = []
    for raw in lines:
        line = raw.rstrip("\n").strip()
        if not line:
            continue
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[2].isdigit() and parts[0][:2] == "20":
            line = parts[3]
        keys.append(line.lstrip("/"))
    return keys


def list_bucket_keys(prefix: str = "") -> list[str]:  # pragma: no cover - needs AWS
    """Every key in the media bucket under a prefix (read-only `ListObjectsV2`)."""
    import boto3

    bucket = settings.AWS_STORAGE_BUCKET_NAME
    if not bucket:
        raise RuntimeError("AWS_STORAGE_BUCKET_NAME is not set")
    client = boto3.client(
        "s3",
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    )
    keys: list[str] = []
    for page in client.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix=prefix
    ):
        keys.extend(obj["Key"] for obj in page.get("Contents", []))
    return keys


def build_inventory(bucket_keys: Iterable[str] | None = None) -> Inventory:
    """Count the library's media. `bucket_keys` is every key in the bucket (or the
    part of it to look at); without it the unused MP3s are not worked out."""
    recordings = Recording.objects.select_related(
        "teacher", "part__unit__book__group"
    ).order_by("id")
    referenced: set[str] = set()
    unlabeled: list[UnlabeledMp3] = []
    with_mp3 = 0
    total = 0
    youtube = YoutubeSummary()
    by_video: dict[str, list[Recording]] = defaultdict(list)

    for recording in recordings.iterator():
        total += 1
        keys = [
            k
            for k in (
                storage_key(recording.audio.name if recording.audio else None),
                storage_key(recording.audio_url),
            )
            if k is not None
        ]
        mp3_keys = [k for k in keys if _is_mp3(k)]
        referenced.update(keys)
        if mp3_keys:
            with_mp3 += 1
            missing = tuple(
                label
                for label, absent in (
                    ("teacher", recording.teacher_id is None),
                    ("date", recording.date is None),
                )
                if absent
            )
            if missing:
                unlabeled.append(
                    UnlabeledMp3(
                        recording_id=recording.pk,
                        where=_where(recording),
                        audio=mp3_keys[0],
                        missing=missing,
                    )
                )
        video = (recording.video_url or "").strip()
        if video:
            youtube.recordings_with_video += 1
            video_id = youtube_video_id(video)
            if video_id:
                youtube.youtube_recordings += 1
                by_video[video_id].append(recording)
            elif is_youtube_host(video):
                youtube.unparsable_youtube_urls.append((recording.pk, video))
            else:
                youtube.other_video_urls += 1

    for reading in TeamimReading.objects.exclude(audio="").exclude(audio=None):
        key = storage_key(reading.audio.name)
        if key:
            referenced.add(key)

    for video_id, rows in sorted(by_video.items()):
        has_audio = any(r.audio or r.audio_url for r in rows)
        youtube.videos.append(
            YoutubeVideo(video_id, tuple(r.pk for r in rows), has_audio)
        )
        if len(rows) > 1:
            youtube.shared_videos += 1
        if not has_audio:
            youtube.youtube_without_audio += len(rows)
    youtube.distinct_videos = len(by_video)

    referenced_mp3s = {k for k in referenced if _is_mp3(k)}
    unused: list[str] | None = None
    bucket_mp3s: int | None = None
    if bucket_keys is not None:
        mp3s = {k for k in (storage_key(b) for b in bucket_keys) if k and _is_mp3(k)}
        bucket_mp3s = len(mp3s)
        unused = sorted(mp3s - referenced)

    return Inventory(
        recordings=total,
        recordings_with_mp3=with_mp3,
        unlabeled=unlabeled,
        referenced_mp3s=len(referenced_mp3s),
        bucket_mp3s=bucket_mp3s,
        unused=unused,
        youtube=youtube,
    )


def top_folder_counts(keys: Iterable[str], depth: int = 2) -> dict[str, int]:
    """How many keys sit under each folder (`archives/Torah`), to see where they are."""
    counts: dict[str, int] = defaultdict(int)
    for key in keys:
        parent = PurePosixPath(key).parent.parts[:depth]
        counts["/".join(parent) or "(root)"] += 1
    return dict(sorted(counts.items()))
