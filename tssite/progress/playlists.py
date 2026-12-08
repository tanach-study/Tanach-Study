"""Playlists: a learner's own podcast (spec 58, J8).

Recordings in the order the learner chooses, optionally paced: N items a
learning day from a start date, skipping שבת and the holidays the schedules
skip (on the learner's own calendar), counted in the learner's own time zone.
An unpaced playlist publishes every item at once. The feed
(tssite/feeds/playlist.py) shows what is due.
"""

import datetime
import uuid
import zoneinfo
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Max

from tssite.media.api import Recording
from tssite.progress.models import LearnerSettings, Playlist, PlaylistItem
from tssite.schedules.api import is_holiday_skip, local_today

MAX_PLAYLISTS = 50
MAX_ITEMS = 500
MAX_PACE = 10
SHABBAT = 5  # date.weekday()
# Release hour for a paced item, in the owner's time zone
RELEASE_HOUR = 5


class PlaylistFull(Exception):
    pass


def playlists_for(user: User) -> list[Playlist]:
    return list(Playlist.objects.filter(user=user))


def playlist_of(user: User, playlist_id: int) -> Playlist | None:
    """The learner's own playlist; None for anyone else's."""
    return Playlist.objects.filter(user=user, id=playlist_id).first()


def playlist_for_token(token: uuid.UUID) -> Playlist | None:
    return Playlist.objects.select_related("user").filter(feed_token=token).first()


def create_playlist(user: User, title: str, description: str = "") -> Playlist:
    if Playlist.objects.filter(user=user).count() >= MAX_PLAYLISTS:
        raise PlaylistFull("too many playlists")
    return Playlist.objects.create(
        user=user, title=title.strip()[:120] or "My playlist", description=description
    )


def update_playlist(
    playlist: Playlist,
    *,
    title: str,
    description: str,
    pace_per_day: int | None,
    start_date: datetime.date | None,
) -> None:
    """Pacing needs both a pace and a start date; either alone turns it off."""
    paced = pace_per_day is not None and start_date is not None
    playlist.title = title.strip()[:120] or playlist.title
    playlist.description = description.strip()[:2000]
    playlist.pace_per_day = min(max(1, pace_per_day or 1), MAX_PACE) if paced else None
    playlist.start_date = start_date if paced else None
    playlist.save(update_fields=["title", "description", "pace_per_day", "start_date"])


def new_feed_token(playlist: Playlist) -> None:
    """Replace the feed's secret: the old link stops working."""
    playlist.feed_token = uuid.uuid4()
    playlist.save(update_fields=["feed_token"])


def items_of(playlist: Playlist) -> list[PlaylistItem]:
    return list(playlist.items.select_related("recording").order_by("sort"))


def add_recording(playlist: Playlist, recording_id: int) -> PlaylistItem | None:
    """Add a recording at the end. None if there is no such recording or it is
    already in the playlist."""
    if not Recording.objects.filter(id=recording_id).exists():
        return None
    with transaction.atomic():
        items = PlaylistItem.objects.select_for_update().filter(playlist=playlist)
        if items.filter(recording_id=recording_id).exists():
            return None
        if items.count() >= MAX_ITEMS:
            raise PlaylistFull("too many items")
        last = items.aggregate(last=Max("sort"))["last"]
        return PlaylistItem.objects.create(
            playlist=playlist,
            recording_id=recording_id,
            sort=0 if last is None else int(last) + 1,
        )


def _renumber(playlist: Playlist, ordered_ids: list[int]) -> None:
    """Write sorts 0..n-1 in `ordered_ids` order. Two passes, so the unique
    (playlist, sort) never sees two rows at one place."""
    items = PlaylistItem.objects.filter(playlist=playlist)
    with transaction.atomic():
        for i, item_id in enumerate(ordered_ids):
            items.filter(id=item_id).update(sort=-1 - i)
        for i, item_id in enumerate(ordered_ids):
            items.filter(id=item_id).update(sort=i)


def remove_item(playlist: Playlist, item_id: int) -> bool:
    deleted, _ = PlaylistItem.objects.filter(playlist=playlist, id=item_id).delete()
    if deleted:
        _renumber(playlist, [i.id for i in items_of(playlist)])
    return bool(deleted)


def move_item(playlist: Playlist, item_id: int, step: int) -> bool:
    """Move an item one place up (-1) or down (+1)."""
    ids = [i.id for i in items_of(playlist)]
    if item_id not in ids or step not in (-1, 1):
        return False
    at = ids.index(item_id)
    to = at + step
    if not 0 <= to < len(ids):
        return False
    ids[at], ids[to] = ids[to], ids[at]
    _renumber(playlist, ids)
    return True


def reorder(playlist: Playlist, item_ids: list[int]) -> bool:
    """Put the items in this order (drag and drop). It must name each item once."""
    current = [i.id for i in items_of(playlist)]
    if sorted(item_ids) != sorted(current) or len(set(item_ids)) != len(item_ids):
        return False
    _renumber(playlist, item_ids)
    return True


def is_learning_day(day: datetime.date, calendar: str) -> bool:
    return day.weekday() != SHABBAT and not is_holiday_skip(day, calendar)


def owner_today(
    playlist: Playlist, now: datetime.datetime
) -> tuple[datetime.date, str, str]:
    """The owner's today, time zone and calendar."""
    learner = LearnerSettings.objects.filter(user_id=playlist.user_id).first()
    zone = learner.timezone if learner else "UTC"
    calendar = learner.calendar if learner else "diaspora"
    return local_today(zone, now), zone, calendar


@dataclass(frozen=True)
class Due:
    item: PlaylistItem
    released: datetime.datetime


def _at(day: datetime.date, zone: str, seconds: int) -> datetime.datetime:
    try:
        tz: datetime.tzinfo = zoneinfo.ZoneInfo(zone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        tz = datetime.UTC
    start = datetime.datetime.combine(day, datetime.time(RELEASE_HOUR), tzinfo=tz)
    return start + datetime.timedelta(seconds=seconds)


def due_items(playlist: Playlist, now: datetime.datetime) -> list[Due]:
    """The items the feed shows now, each with its release time. Paced: the
    first `pace` items on the first learning day on or after the start date,
    the next `pace` on the next learning day, and so on, up to the owner's
    today. Items keep their order by a second apiece on the same day."""
    items = items_of(playlist)
    if playlist.pace_per_day is None or playlist.start_date is None:
        base = playlist.created_at
        return [
            Due(item, base + datetime.timedelta(seconds=i))
            for i, item in enumerate(items)
        ]
    today, zone, calendar = owner_today(playlist, now)
    pace = playlist.pace_per_day
    due: list[Due] = []
    day = playlist.start_date
    index = 0
    while day <= today and index < len(items):
        if is_learning_day(day, calendar):
            for offset in range(pace):
                if index >= len(items):
                    break
                due.append(Due(items[index], _at(day, zone, offset)))
                index += 1
        day += datetime.timedelta(days=1)
    return due


def next_release(playlist: Playlist, now: datetime.datetime) -> datetime.date | None:
    """The next learning day a paced playlist releases something, or None."""
    if playlist.pace_per_day is None or playlist.start_date is None:
        return None
    if len(due_items(playlist, now)) >= playlist.items.count():
        return None
    today, _, calendar = owner_today(playlist, now)
    day = max(today + datetime.timedelta(days=1), playlist.start_date)
    for _ in range(30):
        if is_learning_day(day, calendar):
            return day
        day += datetime.timedelta(days=1)
    return None
