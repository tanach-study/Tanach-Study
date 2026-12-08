"""What every connector result is made of: plain JSON with credit and a link.

Every item names its teacher and "Tanach Study" (`credit`) and links back to
tanachstudy.com (`url`), as the J40 credit policy asks. Text is plain: no
direction marks, so assistants render Hebrew and English correctly.
"""

import re

from django.conf import settings
from django.utils.html import strip_tags

from tssite.catalog.api import Lesson, lesson_label, lesson_path
from tssite.library.api import perek_name
from tssite.people.api import display_name

PUBLISHER = "Tanach Study"
_MARKS = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

type Json = dict[str, object]


def plain(text: str) -> str:
    return " ".join(_MARKS.sub("", strip_tags(text)).split())


def site_url(path: str) -> str:
    return f"{settings.CONNECTOR_SITE_URL}{path}"


def teacher_of(lesson: Lesson) -> str:
    t = lesson.teacher
    return display_name(t.title, t.fname, t.mname, t.lname) if t else ""


def credit(teacher: str = "") -> Json:
    return {"teacher": teacher, "publisher": PUBLISHER}


def lesson_item(lesson: Lesson, start_seconds: int | None = None) -> Json:
    """One class: its title (English and Hebrew), teacher, links and credit."""
    path = lesson_path(lesson)
    if start_seconds:
        path = f"{path}?t={start_seconds}&r={lesson.id}"
    teacher = teacher_of(lesson)
    hebrew = (
        ""
        if lesson.division in ("talmud", "mishna")
        else perek_name(lesson.section, lesson.unit)
    )
    item: Json = {
        "recording_id": lesson.id,
        "title": plain(lesson_label(lesson)),
        "title_he": plain(hebrew),
        "part": (lesson.part or "").upper(),
        "teacher": teacher,
        "url": site_url(path),
        "audio_url": lesson.audio_src or None,
        "youtube_url": lesson.video_url or None,
        "credit": credit(teacher),
    }
    if lesson.description:
        item["description"] = plain(lesson.description)
    return item
