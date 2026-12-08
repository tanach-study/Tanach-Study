"""What a reminder says: today's perek, a button to Today, and how to stop."""

import datetime
from collections.abc import Sequence
from dataclasses import dataclass

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from tssite.catalog.api import TrackUnit, lessons_by_id
from tssite.content.api import PostView, PromptView
from tssite.library.api import perek_name
from tssite.media.api import videos_for_units
from tssite.progress.api import LearnerSettings, Streak
from tssite.schedules.api import DayPlan, Track


@dataclass(frozen=True)
class Perek:
    label: str
    hebrew: str
    teacher: str
    # youtu.be link of the perek's confirmed video, when the learner chose Watch
    watch_url: str = ""


def perakim(steps: tuple[TrackUnit, ...], watch: bool = False) -> list[Perek]:
    videos = videos_for_units(step.unit_id for step in steps) if watch else {}
    by_id = lessons_by_id(step.recording_ids[0] for step in steps if step.recording_ids)
    found: list[Perek] = []
    for step in steps:
        lesson = by_id.get(step.recording_ids[0]) if step.recording_ids else None
        if lesson is None:
            continue
        teacher = lesson.teacher
        found.append(
            Perek(
                label=f"{lesson.section_title or lesson.section} {lesson.unit}",
                hebrew=perek_name(lesson.section, lesson.unit),
                teacher=" ".join(
                    part
                    for part in (teacher.title, teacher.fname, teacher.lname)
                    if part
                )
                if teacher
                else "",
                watch_url=videos[step.unit_id][0].short_url
                if videos.get(step.unit_id)
                else "",
            )
        )
    return found


def unsubscribe_url(learner: LearnerSettings) -> str:
    return (
        f"{settings.REMINDER_SITE_URL}/accounts/reminders/unsubscribe/"
        f"{learner.unsubscribe_token}/"
    )


def reminder_email(
    learner: LearnerSettings,
    track: Track,
    plan: DayPlan,
    streak: Streak,
    day: datetime.date,
    post: PostView | None = None,
    media_pref: str = "listen",
    table: Sequence[PromptView] = (),
) -> EmailMultiAlternatives | None:
    """The day's reminder for a learner, or None if there is nothing to send."""
    found = perakim(plan.steps, watch=media_pref == "watch")
    if not found:
        return None
    site = settings.REMINDER_SITE_URL
    unsubscribe = unsubscribe_url(learner)
    first = found[0]
    subject = f"Today: {' & '.join(p.label for p in found)}"
    if first.hebrew and len(found) == 1:
        subject += f" · {first.hebrew}"
    context = {
        "name": learner.user.first_name or learner.user.get_username(),
        "perakim": found,
        "track": track,
        "number": plan.done_before + 1,
        "total": plan.total,
        "streak": streak.current,
        "today_url": f"{site}/accounts/today/?source=email",
        "settings_url": f"{site}/accounts/reminders/",
        "unsubscribe_url": unsubscribe,
        "day": f"{day:%A, %B} {day.day}",
        # staff's published post for the day (None: nothing is added)
        "post": post,
        # Watch: a video link for each perek that has a confirmed video
        "watching": any(p.watch_url for p in found),
        # Before Shabbat or a chag: published family questions (spec 64)
        "table": list(table),
    }
    message = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string("reminders/daily.txt", context),
        from_email=settings.REMINDER_FROM_EMAIL,
        to=[learner.user.email],
        headers={
            # One-click unsubscribe (RFC 8058), which Gmail and Yahoo require
            "List-Unsubscribe": f"<{unsubscribe}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    message.attach_alternative(
        render_to_string("reminders/daily.html", context), "text/html"
    )
    return message
