"""What the car screen and smart speakers play (spec 78): today's perakim,
Continue, a review on Shabbat and yom tov, and the learner's playlists (spec 58,
when PLAYLISTS_ENABLED is on; Integration 02).

One model for both: `PlayItem`s. The car (CarPlay and Android Auto, through the
app) reads a small browse tree; Alexa plays one item at a time with the
AudioPlayer interface. Titles are short (platform rules for driving), and the
spoken names are English with Sephardic transliteration, as the site writes them.
"""

import datetime
from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth.models import User
from django.utils import timezone

from tssite.catalog.api import Lesson, lessons_by_id
from tssite.progress.api import (
    RecordingPosition,
    due_items,
    is_rest_day,
    playlists_for,
)
from tssite.schedules.api import DayKind, Schedule, featured_by_slug, schedule_day

REVIEW_LOOKBACK_DAYS = 10
# Car lists stay short (platform rules for driving)
MAX_CAR_PLAYLISTS = 10
MAX_CAR_PLAYLIST_ITEMS = 50


@dataclass(frozen=True)
class PlayItem:
    recording_id: int
    title: str  # "Yehoshua 3"
    subtitle: str  # the teacher
    spoken: str  # "Yehoshua, perek 3"
    url: str  # absolute https
    offset_ms: int = 0


def _absolute(url: str) -> str:
    if url.startswith("//"):
        return f"https:{url}"
    if url.startswith("/"):
        return f"{settings.REMINDER_SITE_URL}{url}"
    return url


def _item(lesson: Lesson, offset_ms: int = 0) -> PlayItem | None:
    url = lesson.audio_src
    if not url:
        return None
    name = lesson.section_title or lesson.section
    teacher = lesson.teacher
    return PlayItem(
        recording_id=lesson.id,
        title=f"{name} {lesson.unit}",
        subtitle=" ".join(p for p in (teacher.title, teacher.fname, teacher.lname) if p)
        if teacher
        else "",
        spoken=f"{name}, perek {lesson.unit}",
        url=_absolute(url),
        offset_ms=offset_ms,
    )


def _items(recording_ids: list[int]) -> list[PlayItem]:
    by_id = lessons_by_id(recording_ids)
    found = [_item(by_id[i]) for i in recording_ids if i in by_id]
    return [i for i in found if i is not None]


def personal_schedule(user: User) -> Schedule | None:
    return (
        Schedule.objects.personal()
        .filter(owner=user, active=True)
        .order_by("-created_at")
        .first()
    )


def public_schedule() -> Schedule | None:
    """Unlinked speakers play the featured שניים ליום (VOICE_PUBLIC_SCHEDULE)."""
    return featured_by_slug(settings.VOICE_PUBLIC_SCHEDULE)


@dataclass(frozen=True)
class Today:
    items: list[PlayItem]
    resting: bool  # Shabbat or yom tov: items are a review of the last learning day
    reason: str  # "Shabbat", a holiday, or ""


def today_for(schedule: Schedule | None, day: datetime.date) -> Today:
    if schedule is None:
        return Today([], is_rest_day(day), "")
    pauses = list(schedule.schedulepause_set.all())
    plan = schedule_day(schedule, day, pauses)
    if plan.kind == DayKind.LEARN:
        return Today(
            _items([s.recording_ids[0] for s in plan.steps if s.recording_ids]),
            False,
            "",
        )
    reason = plan.reason[0] if plan.reason else ""
    resting = plan.kind == DayKind.REST and is_rest_day(day)
    if not resting:
        return Today([], False, reason)
    # The review option: the most recent learning day's perakim
    for back in range(1, REVIEW_LOOKBACK_DAYS + 1):
        earlier = schedule_day(schedule, day - datetime.timedelta(days=back), pauses)
        if earlier.kind == DayKind.LEARN:
            return Today(
                _items([s.recording_ids[0] for s in earlier.steps if s.recording_ids]),
                True,
                reason,
            )
    return Today([], True, reason)


def continue_item(user: User) -> PlayItem | None:
    """The recording the learner stopped part-way through most recently."""
    for position in RecordingPosition.objects.filter(
        user=user, position_seconds__gt=0
    ).order_by("-updated_at")[:5]:
        if position.duration_seconds and (
            position.position_seconds >= position.duration_seconds - 15
        ):
            continue
        by_id = lessons_by_id([position.recording_id])
        lesson = by_id.get(position.recording_id)
        item = _item(lesson, position.position_seconds * 1000) if lesson else None
        if item is not None:
            return item
    return None


def item_by_id(recording_id: int) -> PlayItem | None:
    lesson = lessons_by_id([recording_id]).get(recording_id)
    return _item(lesson) if lesson else None


@dataclass(frozen=True)
class CarPlaylist:
    playlist_id: int
    title: str
    items: list[PlayItem]


def car_playlists(user: User, now: datetime.datetime) -> list[CarPlaylist]:
    """The learner's playlists (Track C's model, spec 58) with the items their
    private feed shows now (a paced playlist releases items day by day), in
    order. Empty unless PLAYLISTS_ENABLED is on."""
    if not settings.PLAYLISTS_ENABLED:
        return []
    out: list[CarPlaylist] = []
    for playlist in playlists_for(user)[:MAX_CAR_PLAYLISTS]:
        due = due_items(playlist, now)[:MAX_CAR_PLAYLIST_ITEMS]
        out.append(
            CarPlaylist(
                playlist.pk,
                playlist.title,
                _items([d.item.recording_id for d in due]),
            )
        )
    return out


def browse_tree(
    user: User, day: datetime.date, now: datetime.datetime | None = None
) -> dict[str, object]:
    """The car's media browser: Today, Continue, My playlists (when playlists
    are on), and nothing text-heavy."""
    today = today_for(personal_schedule(user), day)
    resume = continue_item(user)

    def node(item: PlayItem) -> dict[str, object]:
        return {
            "id": str(item.recording_id),
            "title": item.title,
            "subtitle": item.subtitle,
            "url": item.url,
            "offset_ms": item.offset_ms,
        }

    tree: dict[str, object] = {
        "today": {
            "title": f"Review ({today.reason})" if today.resting else "Today",
            "items": [node(i) for i in today.items],
        },
        "continue": {
            "title": "Continue",
            "items": [node(resume)] if resume else [],
        },
    }
    if settings.PLAYLISTS_ENABLED:
        tree["playlists"] = {
            "title": "My playlists",
            "lists": [
                {
                    "id": f"playlist-{p.playlist_id}",
                    "title": p.title,
                    "items": [node(i) for i in p.items],
                }
                for p in car_playlists(user, now or timezone.now())
            ],
        }
    return tree
