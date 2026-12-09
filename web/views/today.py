"""The home page's Today block: today's class and one tap to start it.

The page is cached and shared by every visitor, so nothing here depends on who is
asking. "Today" is the day in New York (the same for everyone, whatever the
server's clock says). The class comes from the first schedule that has one today;
with no schedule (or no class today) the block still offers a way to start.
"""

import datetime
from zoneinfo import ZoneInfo

from hdate import HDate

from tssite.catalog.api import Lesson
from tssite.core.files import cdn_url, file_url
from tssite.core.paths import perek_path
from tssite.schedules.api import Schedule

from .common import Context

PAGE_TIMEZONE = ZoneInfo("America/New_York")
START_URL = "/tanach-study/"
SCHEDULES_URL = "/schedules/"


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return datetime.datetime.now(PAGE_TIMEZONE)


def _label(lesson: Lesson) -> str:
    return f"{lesson.section_title} {lesson.unit}"


def _todays_class(day: datetime.date) -> tuple[Schedule, Lesson] | None:
    for schedule in Schedule.objects.prefetch_related("schedulepause_set"):
        if schedule.start_date > day:
            continue
        items = schedule.get_classes(until=day)
        if items and items[-1][0] == day:
            return schedule, items[-1][1]
    return None


def today_block() -> Context:
    """What marketing/today.html shows (block type "today")."""
    day = _now().astimezone(PAGE_TIMEZONE).date()
    block: Context = {
        "date": f"{day:%A, %B} {day.day}",
        "hebrew_date": HDate(day, hebrew=True).hebrew_date,
        "schedules_url": SCHEDULES_URL,
        "start_url": START_URL,
        "lesson": None,
    }
    found = _todays_class(day)
    if found:
        schedule, lesson = found
        block["lesson"] = {
            "label": _label(lesson),
            "schedule": schedule.name,
            "schedule_url": f"/schedules/{schedule.id}/",
            "url": perek_path(lesson.section, lesson.unit),
            "audio": file_url(lesson.audio) or cdn_url(lesson.audio_url),
            "teacher": str(lesson.teacher) if lesson.teacher else "",
        }
    return block
