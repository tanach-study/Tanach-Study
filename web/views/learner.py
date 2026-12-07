"""What the learner's own pages (Schedule, Today, My learning) share: the tab
bar, the page wrapper, and how a step of a track is shown.

These pages are under /accounts/ (never cached; see web/views/private.py) and
extend web/templates/learner/base.html.
"""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext, gettext_noop

from tssite.catalog.api import (
    Lesson,
    TrackUnit,
    lesson_label,
    lesson_path,
    lessons_by_id,
)
from tssite.library.api import perek_name
from tssite.people.api import display_name
from tssite.progress.api import LearnerSettings
from tssite.schedules.api import Schedule

from .common import Context

# Steps from these are not perakim of Nach (they have no Hebrew perek name)
OTHER_CORPORA = frozenset({"torah", "parasha", "mishna", "talmud"})

# (key, label, path) of the learner's tabs, in order
TABS: tuple[tuple[str, str, str], ...] = (
    ("today", gettext_noop("Today"), "/accounts/today/"),
    ("schedule", gettext_noop("Schedule"), "/accounts/schedule/"),
    ("me", gettext_noop("My learning"), "/accounts/me/"),
    ("account", gettext_noop("Account"), "/accounts/profile/"),
)


@dataclass(frozen=True)
class Listen:
    """One recording of a step: a part of the perek."""

    recording_id: int
    audio: str
    state: str
    teacher: str
    part: str


@dataclass(frozen=True)
class StepView:
    """A perek of a learner's track, as the pages show it."""

    unit_id: int
    label: str
    hebrew: str
    url: str
    listens: tuple[Listen, ...]

    @property
    def first_recording_id(self) -> int | None:
        return self.listens[0].recording_id if self.listens else None


def _teacher(lesson: Lesson) -> str:
    teacher = lesson.teacher
    if teacher is None:
        return ""
    return display_name(teacher.title, teacher.fname, teacher.mname, teacher.lname)


def step_views(units: Sequence[TrackUnit]) -> list[StepView]:
    """The steps as the pages show them (one query for all their lessons)."""
    by_id = lessons_by_id(i for unit in units for i in unit.recording_ids)
    steps: list[StepView] = []
    for unit in units:
        lessons = [by_id[i] for i in unit.recording_ids if i in by_id]
        if not lessons:
            continue
        first = lessons[0]
        steps.append(
            StepView(
                unit_id=unit.unit_id,
                label=lesson_label(first),
                hebrew=""
                if first.division in OTHER_CORPORA
                else perek_name(first.section, first.unit),
                url=lesson_path(first),
                listens=tuple(
                    Listen(
                        recording_id=lesson.id,
                        audio=lesson.audio_src,
                        state=lesson.audio_state,
                        teacher=_teacher(lesson),
                        part=(lesson.part or "").upper(),
                    )
                    for lesson in lessons
                ),
            )
        )
    return steps


def short_day(day: datetime.date) -> str:
    return f"{day:%a, %b} {day.day}"


def long_day(day: datetime.date) -> str:
    return f"{day:%A, %B} {day.day}, {day.year}"


def active_schedule(user: User) -> Schedule | None:
    return (
        Schedule.objects.personal()
        .filter(owner=user, active=True)
        .order_by("-created_at")
        .first()
    )


def learner_settings(user: User) -> LearnerSettings:
    settings, _ = LearnerSettings.objects.get_or_create(user=user)
    return settings


def render_learner(
    request: HttpRequest,
    template: str,
    context: Context,
    tab: str,
    status: int = 200,
) -> HttpResponse:
    page: Context = {
        "tabs": [
            {
                "label": gettext(label),
                "url": url,
                "current": key == tab,
            }
            for key, label, url in TABS
        ],
    }
    page.update(context)
    return render(request, template, page, status=status)
