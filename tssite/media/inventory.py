"""A fresh count of the recordings library's media: what is unlabeled, what is
unused and what lives on YouTube. Read-only: nothing here writes to the database
or to S3.

* An **unlabeled MP3** is a recording that has an MP3 (an uploaded file or an
  `audio_url`) but is not properly labeled as a class: no teacher (or the
  placeholder teacher "Testing"), or no date. A page or a feed cannot say who
  taught it or when.
* An **unused MP3** is a file in the bucket that no recording points to: not as
  `Recording.audio`, not as `Recording.audio_url`, not as `TeamimReading.audio`.
  This needs a listing of the bucket (a file of keys, or S3 itself).
* A **missing file** is a file a recording or a teamim reading points to
  (`Recording.audio`, a `Recording.audio_url` on the CDN, `TeamimReading.audio`)
  that is not in the bucket: its page shows a player that cannot play. This
  needs a listing of the bucket too.
* **YouTube videos** are the channel's videos (the audit counted 2,120): given a
  list of the channel's video ids (`channel_video_ids`), each is *linked* when
  some recording's `video_url` points to it, so a page can show it, and
  *unlinked* otherwise. Without that list, only the recordings' own
  `video_url`s are counted.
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
PLACEHOLDER_TEACHER = "Testing"  # the last name of the empty test rows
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
class MissingFile:
    """A file that a row points to and the bucket does not have."""

    model: str  # "recording" or "teamim"
    row_id: int
    field: str  # "audio" or "audio_url"
    key: str
    where: str  # "corpus/book/unit/part", from the library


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
    channel_videos: int | None = None  # None: no list of the channel's videos
    linked_channel_videos: int = 0
    unlinked_channel_videos: list[str] | None = None


@dataclass
class Inventory:
    recordings: int
    recordings_with_mp3: int
    unlabeled: list[UnlabeledMp3]
    referenced_mp3s: int
    bucket_mp3s: int | None  # None: no bucket listing was given
    unused: list[str] | None
    youtube: YoutubeSummary
    # Recordings with no audio, audio address or video; the placeholder ones
    # (teacher "Testing") are the empty test rows.
    without_media: int = 0
    placeholders: int = 0
    # Recordings whose uploaded file and `audio_url` point to different keys.
    audio_conflicts: list[int] = field(default_factory=list)
    # Files the rows point to that are not in the bucket (None: no listing)
    missing: list[MissingFile] | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "recordings": self.recordings,
            "recordings_with_mp3": self.recordings_with_mp3,
            "unlabeled_mp3s": len(self.unlabeled),
            "unlabeled_by_reason": self.unlabeled_by_reason(),
            "without_media": self.without_media,
            "placeholders": self.placeholders,
            "audio_conflicts": self.audio_conflicts,
            "referenced_mp3s": self.referenced_mp3s,
            "bucket_mp3s": self.bucket_mp3s,
            "unused_mp3s": None if self.unused is None else len(self.unused),
            "missing_files": None if self.missing is None else len(self.missing),
            "youtube_videos": self.youtube.channel_videos
            if self.youtube.channel_videos is not None
            else self.youtube.distinct_videos,
            "youtube": asdict(self.youtube),
            "unlabeled": [asdict(u) for u in self.unlabeled],
            "unused": self.unused,
            "missing": None
            if self.missing is None
            else [asdict(m) for m in self.missing],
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


def cdn_bucket() -> str:
    """The bucket the site's media is served from: CloudFront serves
    `CDN_BASE_URL` from the bucket of the same name (cdn.tanachstudy.com). It is
    not `AWS_STORAGE_BUCKET_NAME`, the raw bucket the admin uploads to."""
    return (urlparse(settings.CDN_BASE_URL).hostname or "").lower()


def list_bucket_keys(
    bucket: str, prefix: str = ""
) -> list[str]:  # pragma: no cover - needs AWS
    """Every key in a bucket under a prefix (read-only `ListObjectsV2`)."""
    import boto3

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


def channel_ids_from_lines(lines: Iterable[str]) -> list[str]:
    """Video ids from a file listing the channel's videos.

    Each line is a bare id, a YouTube address, or a JSON object with an `id` or
    `url` (the lines of `yt-dlp --flat-playlist -j`).
    """
    ids: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            line = str(obj.get("id") or obj.get("url") or "")
        found = youtube_video_id(line) or (
            line if len(line) == _VIDEO_ID_LENGTH and "/" not in line else None
        )
        if found:
            ids.append(found)
    return ids


def build_inventory(
    bucket_keys: Iterable[str] | None = None,
    channel_video_ids: Iterable[str] | None = None,
    prefix: str = "",
    check_missing: bool = True,
) -> Inventory:
    """Count the library's media. `bucket_keys` is every key in the bucket under
    `prefix` (the part of it to look at); without it the unused MP3s and the
    missing files are not worked out, and only files under `prefix` can be
    missing. `check_missing=False` skips the missing files: for a listing that
    is not of the CDN bucket, where every file would look missing.
    `channel_video_ids` is every video on the YouTube channel; without it the
    channel's videos are not counted."""
    recordings = Recording.objects.select_related(
        "teacher", "part__unit__book__group"
    ).order_by("id")
    referenced: set[str] = set()
    unlabeled: list[UnlabeledMp3] = []
    with_mp3 = 0
    total = 0
    youtube = YoutubeSummary()
    without_media = 0
    placeholders = 0
    conflicts: list[int] = []
    by_video: dict[str, list[Recording]] = defaultdict(list)
    # every file a row points to, to check against the bucket
    pointers: list[MissingFile] = []

    for recording in recordings.iterator():
        total += 1
        fields = (
            ("audio", storage_key(recording.audio.name if recording.audio else None)),
            ("audio_url", storage_key(recording.audio_url)),
        )
        keys = [k for _, k in fields if k is not None]
        for name, k in fields:
            if k is not None:
                pointers.append(
                    MissingFile("recording", recording.pk, name, k, _where(recording))
                )
        mp3_keys = [k for k in keys if _is_mp3(k)]
        if len(set(keys)) > 1:
            conflicts.append(recording.pk)
        if not keys and not (recording.video_url or "").strip():
            without_media += 1
            if (
                recording.teacher is not None
                and recording.teacher.lname == PLACEHOLDER_TEACHER
            ):
                placeholders += 1
        referenced.update(keys)
        if mp3_keys:
            with_mp3 += 1
            missing = tuple(
                label
                for label, absent in (
                    (
                        "teacher",
                        recording.teacher is None
                        or recording.teacher.lname == PLACEHOLDER_TEACHER,
                    ),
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

    readings = TeamimReading.objects.exclude(audio="").exclude(audio=None)
    for reading in readings.select_related("recording__part__unit__book__group"):
        key = storage_key(reading.audio.name)
        if key:
            referenced.add(key)
            pointers.append(
                MissingFile(
                    "teamim", reading.pk, "audio", key, _where(reading.recording)
                )
            )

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
    if channel_video_ids is not None:
        channel = set(channel_video_ids)
        youtube.channel_videos = len(channel)
        youtube.linked_channel_videos = len(channel & by_video.keys())
        youtube.unlinked_channel_videos = sorted(channel - by_video.keys())

    referenced_mp3s = {k for k in referenced if _is_mp3(k)}
    unused: list[str] | None = None
    bucket_mp3s: int | None = None
    missing_files: list[MissingFile] | None = None
    if bucket_keys is not None:
        in_bucket = {k for k in (storage_key(b) for b in bucket_keys) if k}
        mp3s = {k for k in in_bucket if _is_mp3(k)}
        bucket_mp3s = len(mp3s)
        unused = sorted(mp3s - referenced)
        missing_files = (
            None
            if not check_missing
            else [
                p
                for p in pointers
                if p.key.startswith(prefix) and p.key not in in_bucket
            ]
        )

    return Inventory(
        recordings=total,
        recordings_with_mp3=with_mp3,
        unlabeled=unlabeled,
        referenced_mp3s=len(referenced_mp3s),
        bucket_mp3s=bucket_mp3s,
        unused=unused,
        youtube=youtube,
        without_media=without_media,
        placeholders=placeholders,
        audio_conflicts=conflicts,
        missing=missing_files,
    )


def top_folder_counts(keys: Iterable[str], depth: int = 2) -> dict[str, int]:
    """How many keys sit under each folder (`archives/Torah`), to see where they are."""
    counts: dict[str, int] = defaultdict(int)
    for key in keys:
        parent = PurePosixPath(key).parent.parts[:depth]
        counts["/".join(parent) or "(root)"] += 1
    return dict(sorted(counts.items()))
