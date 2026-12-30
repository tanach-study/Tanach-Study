"""The sections of the Tanach perek page beyond the text and the players.

The page shows everything for a perek in one place. Each section here is shown
only when it has content: the teachers and the video come from the recordings,
the daily summary from `tssite.library.summaries`; the further reading is empty
until its source exists, and the page draws nothing for it.
"""

from collections.abc import Iterable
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
    part: int | None = None
    """On a page with a part picker (the mishnayot of a perek), the position of
    the part it belongs to; only the picked part's video is shown."""
    hidden: bool = False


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


def class_video(url: str | None, title: str, teacher: str) -> PerekVideo | None:
    """The video at a recording's `video_url`, or None when it has no usable one.

    YouTube videos are embedded from youtube-nocookie.com, which sets no cookies
    until the video is played; any other https address is shown as a link.
    """
    url = (url or "").strip()
    if not url.startswith("https://"):
        return None
    video = youtube_video_id(url)
    return PerekVideo(
        title=title,
        teacher=teacher,
        embed_url=f"https://www.youtube-nocookie.com/embed/{video}?enablejsapi=1"
        if video
        else None,
        watch_url=f"https://www.youtube.com/watch?v={video}" if video else url,
    )


def unique_videos(videos: Iterable[PerekVideo | None]) -> list[PerekVideo]:
    """The videos in order, each address once."""
    seen: set[str] = set()
    out = []
    for video in videos:
        if video is not None and video.watch_url not in seen:
            seen.add(video.watch_url)
            out.append(video)
    return out


def perek_videos(lessons: list[Lesson], unit_label: str) -> list[PerekVideo]:
    """The videos of the perek's classes, one per distinct address."""

    def video(lesson: Lesson) -> PerekVideo | None:
        part = _part_label(lesson)
        return class_video(
            lesson.video_url,
            f"{unit_label}, {part}" if part else unit_label,
            _name(lesson.teacher) if lesson.teacher else "",
        )

    return unique_videos(video(lesson) for lesson in lessons)
