"""A schedule as a calendar feed (iCalendar, RFC 5545), written by hand.

One all-day event for each learning day over the next 60 days, so Google, Apple
and Outlook calendars show tomorrow's perek. All-day events are plain dates
(`VALUE=DATE`), so they never move with a time zone. There are no events on
Shabbat, yom tov or a paused day, because the schedule has no class then.

The summary puts the Hebrew first, then the English, separated by " · ", so a
calendar that cannot do right-to-left text still reads correctly:
"יהושע ג׳ · Yehoshua 3".
"""

import datetime
from collections.abc import Iterable
from dataclasses import dataclass

from django.conf import settings

from tssite.catalog.api import lesson_label, lesson_path, lessons_by_id
from tssite.library.api import perek_name
from tssite.schedules.api import DayKind, Schedule, schedule_day, track_of

DAYS_AHEAD = 60
PRODID = "-//Tanach Study//Schedule//EN"
# Not perakim of Nach: they have no Hebrew perek name
_OTHER_CORPORA = frozenset({"torah", "parasha", "mishna", "talmud"})


@dataclass(frozen=True)
class Event:
    uid: str
    day: datetime.date
    summary: str
    description: str
    url: str


def escape(text: str) -> str:
    """A TEXT value: backslash, semicolon, comma and newlines escaped."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def fold(line: str) -> str:
    """Lines are at most 75 octets: longer ones continue on the next line after a
    space (never in the middle of a UTF-8 character)."""
    encoded = line.encode()
    if len(encoded) <= 75:
        return line
    parts: list[str] = []
    current = ""
    limit = 75
    for char in line:
        if len((current + char).encode()) > limit:
            parts.append(current)
            current = char
            limit = 74  # the leading space of a continuation counts
        else:
            current += char
    parts.append(current)
    return "\r\n ".join(parts)


def calendar(name: str, events: Iterable[Event], stamp: datetime.datetime) -> str:
    """The text of an .ics file (CRLF line ends)."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape(name)}",
        "REFRESH-INTERVAL;VALUE=DURATION:P1D",
        "X-PUBLISHED-TTL:PT1D",
    ]
    stamped = stamp.astimezone(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    for event in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{event.uid}",
            f"DTSTAMP:{stamped}",
            f"DTSTART;VALUE=DATE:{event.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{event.day + datetime.timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{escape(event.summary)}",
            f"DESCRIPTION:{escape(event.description)}",
            f"URL:{event.url}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(fold(line) + "\r\n" for line in lines)


def schedule_events(
    schedule: Schedule, today: datetime.date, calendar_kept: str | None = None
) -> list[Event]:
    """The schedule's learning days from `today` for the next 60 days."""
    track = track_of(schedule.track)
    units = None if track.calendar_driven else track.units()
    pauses = list(schedule.schedulepause_set.all())
    kept = calendar_kept or schedule.calendar
    site = settings.REMINDER_SITE_URL
    events: list[Event] = []
    for offset in range(DAYS_AHEAD):
        day = today + datetime.timedelta(days=offset)
        plan = schedule_day(schedule, day, pauses, units, kept)
        if plan.kind == DayKind.FINISHED:
            break
        if plan.kind != DayKind.LEARN:
            continue
        by_id = lessons_by_id(s.recording_ids[0] for s in plan.steps if s.recording_ids)
        names: list[str] = []
        notes: list[str] = []
        first_url = ""
        for step in plan.steps:
            lesson = by_id.get(step.recording_ids[0]) if step.recording_ids else None
            if lesson is None:
                continue
            english = lesson_label(lesson)
            hebrew = (
                ""
                if lesson.division in _OTHER_CORPORA
                else perek_name(lesson.section, lesson.unit)
            )
            names.append(f"{hebrew} · {english}" if hebrew else english)
            url = f"{site}{lesson_path(lesson)}"
            notes.append(f"{english}: {url}")
            first_url = first_url or url
        if not names:
            continue
        events.append(
            Event(
                uid=f"{schedule.id}-{day.isoformat()}@tanachstudy.com",
                day=day,
                summary="; ".join(names),
                description="\n".join(notes),
                url=first_url,
            )
        )
    return events
