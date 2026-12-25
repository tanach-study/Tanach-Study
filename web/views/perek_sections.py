"""The sections of the Tanach perek page beyond the text and the players.

The page shows everything for a perek in one place. Each section here is shown
only when it has content: the teachers and the video come from the recordings
today; the summary and the further reading are empty until their sources exist,
and the page draws nothing for them.
"""

from dataclasses import dataclass

from tssite.catalog.api import Lesson, teachers
from tssite.media.api import youtube_video_id
from tssite.people.api import Teacher, display_name


@dataclass(frozen=True)
class PerekTeacher:
    """Someone who taught or read this perek, once, with what they did."""

    name: str
    image: str | None
    url: str | None
    roles: tuple[str, ...]


@dataclass(frozen=True)
class PerekVideo:
    """A video of a class on this perek."""

    title: str
    teacher: str
    embed_url: str | None
    """The address to put in an iframe; None when it is not a YouTube video.

    It turns on YouTube's message protocol, so playing it can pause the class
    and playing the class can pause it (media-exclusive.js).
    """
    watch_url: str


@dataclass(frozen=True)
class PerekSummary:
    """A short summary of the perek, credited to its source."""

    paragraphs: tuple[str, ...]
    credit: str
    source_url: str | None = None
    language: str = "en"


@dataclass(frozen=True)
class FurtherReading:
    """A link to read more about the perek, with a line on what it is."""

    title: str
    url: str
    synopsis: str = ""


def _part_label(lesson: Lesson) -> str:
    return f"Part {lesson.part.upper()}" if lesson.part else ""


def _name(person: Teacher) -> str:
    return display_name(person.title, person.fname, person.mname, person.lname).strip()


def _teacher_url(teacher: Teacher) -> str | None:
    # The Teachers pages list only people with a title, first and last name
    if teacher.title and teacher.fname and teacher.lname:
        return f"/teachers/{teachers.slug_of(teacher)}/"
    return None


def perek_teachers(lessons: list[Lesson]) -> list[PerekTeacher]:
    """Everyone on the perek in page order: the class teachers, then the readers."""
    order: list[int] = []
    people: dict[int, Teacher] = {}
    roles: dict[int, list[str]] = {}
    names: dict[int, str] = {}

    def add(person: Teacher, name: str, role: str) -> None:
        if person.id not in people:
            order.append(person.id)
            people[person.id] = person
            names[person.id] = name
            roles[person.id] = []
        if role not in roles[person.id]:
            roles[person.id].append(role)

    many = len(lessons) > 1
    for lesson in lessons:
        if lesson.teacher is not None:
            t = lesson.teacher
            part = _part_label(lesson)
            role = f"Class, {part}" if many and part else "Class"
            add(t, _name(t), role)
    for lesson in lessons:
        for item in lesson.teamim:
            if item.reader is not None:
                r = item.reader
                add(r, _name(r), "Te'amim reading")
    # Only people with a recording have a Teachers page; a reader may have none
    teaching = {lesson.teacher.id for lesson in lessons if lesson.teacher is not None}
    return [
        PerekTeacher(
            name=names[pk],
            image=people[pk].image_url,
            url=_teacher_url(people[pk]) if pk in teaching else None,
            roles=tuple(roles[pk]),
        )
        for pk in order
    ]


def perek_videos(lessons: list[Lesson], unit_label: str) -> list[PerekVideo]:
    """The videos of the perek's classes, one per distinct address."""
    seen: set[str] = set()
    videos = []
    for lesson in lessons:
        url = (lesson.video_url or "").strip()
        if not url or url in seen or not url.startswith("https://"):
            continue
        seen.add(url)
        t = lesson.teacher
        teacher = _name(t) if t else ""
        part = _part_label(lesson)
        video = youtube_video_id(url)
        videos.append(
            PerekVideo(
                title=f"{unit_label}, {part}" if part else unit_label,
                teacher=teacher,
                embed_url=f"https://www.youtube.com/embed/{video}?enablejsapi=1"
                if video
                else None,
                watch_url=f"https://www.youtube.com/watch?v={video}" if video else url,
            )
        )
    return videos
