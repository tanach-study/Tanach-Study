"""Which site track each of the YouTube channel's playlists feeds, and where a
video goes from the playlists it is in.

The mapping is `tssite/media/data/youtube_playlists.json`, one entry a playlist:

* `mapped`: the playlist is one track (a corpus, its group, and a book when the
  playlist covers one book; a series and the teacher when they tell tracks apart).
  A new video in it is sorted into that track.
* `proposed`: a best guess at the track that nobody has confirmed yet. A video
  only in proposed playlists is reported as proposed, not sorted; changing the
  status to `mapped` confirms it.
* `skip`: not a study track (events, siyumim, guest speakers). A video only in
  skipped playlists is left alone.

A playlist that is not in the file at all is *unmapped*: its videos are reported
so someone adds it. Placing a video does not touch the database; the channel sync
(which lists the videos and their playlists) and the perek matcher (which picks
the unit and part inside the track) build on `Placement`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from tssite.library.api import Book, BookGroup
from tssite.media.inventory import youtube_video_id

DATA_FILE = Path(__file__).resolve().parent / "data" / "youtube_playlists.json"
CORPORA = frozenset(
    {
        "torah",
        "neviim_rishonim",
        "neviim_aharonim",
        "tere_assar",
        "ketuvim",
        "mishna",
        "talmud",
        "parasha",
    }
)
_VIDEO_ID_LENGTH = 11
_PLAYLIST_ID = r"^PL[A-Za-z0-9_-]+$"

PlaylistStatus = Literal["mapped", "proposed", "skip"]
Outcome = Literal[
    "sorted", "proposed", "conflict", "unmapped", "skipped", "no-playlist"
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True, order=True)
class Track:
    """A place in the library a video belongs to, above the unit and part.

    `book` is empty when the playlist spans a whole group (a Parasha Plus track
    covers every sefer); `series` and `teacher` are empty when they do not matter.
    """

    corpus: str
    group: str = ""
    book: str = ""
    series: str = ""
    teacher: str = ""

    @property
    def key(self) -> str:
        """`corpus/group/book`, plus `@series` and `~teacher` when set."""
        key = "/".join(p for p in (self.corpus, self.group, self.book) if p)
        if self.series:
            key += f"@{self.series}"
        if self.teacher:
            key += f"~{self.teacher}"
        return key


class PlaylistEntry(_Model):
    playlist_id: str = Field(pattern=_PLAYLIST_ID)
    # The playlist's title on YouTube when the file was checked, for people.
    title: str
    status: PlaylistStatus
    corpus: str = ""
    group: str = ""
    book: str = ""
    series: str = ""
    teacher: str = ""
    # Another playlist this one is a section of (its videos are in both): a video
    # in both goes to this playlist's track.
    part_of: str = ""
    note: str = ""

    @model_validator(mode="after")
    def _track_fields(self) -> PlaylistEntry:
        has_track = any((self.corpus, self.group, self.book, self.series, self.teacher))
        if self.status == "skip":
            if has_track:
                raise ValueError(f"{self.playlist_id}: a skipped playlist has no track")
            return self
        if self.corpus not in CORPORA:
            raise ValueError(f"{self.playlist_id}: unknown corpus {self.corpus!r}")
        if self.book and not self.group:
            raise ValueError(f"{self.playlist_id}: a book needs its group")
        return self

    @property
    def track(self) -> Track | None:
        if self.status == "skip":
            return None
        return Track(self.corpus, self.group, self.book, self.series, self.teacher)


class PlaylistMap(_Model):
    channel_id: str
    # When the list of playlists was last compared with the channel.
    checked: date
    playlists: list[PlaylistEntry]

    @model_validator(mode="after")
    def _unique(self) -> PlaylistMap:
        seen: set[str] = set()
        for entry in self.playlists:
            if entry.playlist_id in seen:
                raise ValueError(f"{entry.playlist_id} is listed twice")
            seen.add(entry.playlist_id)
        for entry in self.playlists:
            if entry.part_of and entry.part_of not in seen:
                raise ValueError(
                    f"{entry.playlist_id}: part_of {entry.part_of} is not listed"
                )
            if entry.part_of == entry.playlist_id:
                raise ValueError(f"{entry.playlist_id} is part of itself")
        return self

    def get(self, playlist_id: str) -> PlaylistEntry | None:
        return self._by_id().get(playlist_id)

    def _by_id(self) -> dict[str, PlaylistEntry]:
        return {e.playlist_id: e for e in self.playlists}


_MAP = TypeAdapter(PlaylistMap)


def parse_playlist_map(raw: bytes | str) -> PlaylistMap:
    return _MAP.validate_json(raw)


@cache
def playlist_map() -> PlaylistMap:
    """The mapping in `data/youtube_playlists.json`, parsed once."""
    return parse_playlist_map(DATA_FILE.read_bytes())


@dataclass(frozen=True)
class Placement:
    """Where one video goes, and why.

    * `sorted`: its mapped playlists all name one track.
    * `proposed`: no mapped playlist, and its proposed playlists name one track.
    * `conflict`: its playlists name more than one track; `candidates` lists them.
    * `unmapped`: no mapped or proposed playlist, and at least one playlist is not
      in the file (`unmapped` names them).
    * `skipped`: only in skipped playlists.
    * `no-playlist`: in no playlist at all.
    """

    video_id: str
    outcome: Outcome
    track: Track | None
    playlists: tuple[str, ...]
    candidates: tuple[Track, ...] = ()
    unmapped: tuple[str, ...] = ()


def place_video(
    video_id: str, playlist_ids: Iterable[str], mapping: PlaylistMap
) -> Placement:
    """Sort one video into a track from the playlists it is in.

    A mapped playlist outranks a proposed one, and both outrank skipped ones, so
    a class that is also in an event playlist still lands in its track. A
    playlist that is `part_of` another one the video is in outranks that one.
    """
    playlists = tuple(dict.fromkeys(playlist_ids))
    unmapped = tuple(p for p in playlists if mapping.get(p) is None)
    outranked = {
        entry.part_of
        for pid in playlists
        if (entry := mapping.get(pid)) is not None and entry.part_of
    }
    by_status: dict[PlaylistStatus, set[Track]] = {"mapped": set(), "proposed": set()}
    for pid in playlists:
        entry = mapping.get(pid)
        if pid in outranked:
            continue
        if entry is not None and (track := entry.track) is not None:
            by_status[entry.status].add(track)

    for status in ("mapped", "proposed"):
        tracks = by_status[status]
        if len(tracks) == 1:
            outcome: Outcome = "sorted" if status == "mapped" else "proposed"
            return Placement(
                video_id, outcome, next(iter(tracks)), playlists, (), unmapped
            )
        if len(tracks) > 1:
            return Placement(
                video_id, "conflict", None, playlists, tuple(sorted(tracks)), unmapped
            )
    if unmapped:
        return Placement(video_id, "unmapped", None, playlists, (), unmapped)
    if playlists:
        return Placement(video_id, "skipped", None, playlists)
    return Placement(video_id, "no-playlist", None, playlists)


def playlist_memberships_from_lines(lines: Iterable[str]) -> dict[str, list[str]]:
    """Each video's playlists, from a listing of the channel's playlists.

    A line is either a JSON object with a video `id` (or `url`) and a
    `playlist_id`, as `yt-dlp --flat-playlist -j <playlist address>` prints for
    each video, or a playlist id and a video id (or address) separated by
    whitespace. Other lines are ignored. Videos keep the order they first appear.
    """
    memberships: dict[str, list[str]] = {}
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        playlist: str
        video: str
        if line.startswith("{"):
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            playlist = str(obj.get("playlist_id") or "")
            video = str(obj.get("id") or obj.get("url") or "")
        else:
            parts = line.split()
            if len(parts) != 2:
                continue
            playlist, video = parts
        video_id = youtube_video_id(video) or (video if _is_bare_id(video) else None)
        if not playlist or video_id is None:
            continue
        in_lists = memberships.setdefault(video_id, [])
        if playlist not in in_lists:
            in_lists.append(playlist)
    return memberships


def _is_bare_id(value: str) -> bool:
    return len(value) == _VIDEO_ID_LENGTH and "/" not in value


def sort_videos(
    memberships: Mapping[str, Iterable[str]],
    mapping: PlaylistMap,
    channel_video_ids: Iterable[str] | None = None,
) -> list[Placement]:
    """Place every video: the channel's, when its list is given (a video in no
    playlist is then `no-playlist`), otherwise every video in a playlist."""
    videos = (
        list(dict.fromkeys(channel_video_ids))
        if channel_video_ids is not None
        else list(memberships)
    )
    return [place_video(v, memberships.get(v, ()), mapping) for v in videos]


def track_in_library(track: Track) -> bool:
    """Whether the library has the track's group and, when it names one, its book.

    The series and teacher are not checked: a new round or teacher can start
    before its first recording exists.
    """
    if track.book:
        return Book.objects.filter(
            group__corpus_id=track.corpus, group__slug=track.group, slug=track.book
        ).exists()
    return BookGroup.objects.filter(corpus_id=track.corpus, slug=track.group).exists()
