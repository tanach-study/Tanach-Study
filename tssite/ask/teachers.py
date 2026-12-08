"""Ask a teacher (S24): a question no class answers goes to our teachers, and
their answer comes back as a real class at the minute.

1. A signed-in learner forwards a question (`forward_to_teachers`): it is linked
   to their account and joins the queue (`TeacherQuestion`, status open).
2. Staff assign a teacher in the admin. When a teacher answers it in a class,
   staff set the recording and the minute and mark it answered.
3. `send_teacher_answers` (a scheduler, with the reminders) emails the learner a
   link to that class at that minute, once, and never on שבת or יום טוב in the
   learner's own time zone (nor late on the day before: REMINDER_EREV_LATEST_HOUR).
"""

import datetime
import logging
import zoneinfo
from dataclasses import dataclass, field

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import EmailMultiAlternatives
from django.db import transaction

from tssite.ask.models import Question, TeacherQuestion
from tssite.ask.service import AskResult
from tssite.catalog.api import lesson_label, lesson_path, lessons_by_id
from tssite.progress.api import LearnerSettings, is_rest_day
from tssite.reminders.api import DjangoSender, EmailSender, SesSender, can_email

logger = logging.getLogger(__name__)


class CannotForward(Exception):
    """No such question, or it was already sent to the teachers."""


@transaction.atomic
def forward_to_teachers(question_id: int, user: User) -> TeacherQuestion:
    question = Question.objects.select_for_update().filter(pk=question_id).first()
    if question is None or question.answer_status == Question.Status.FORWARDED:
        raise CannotForward
    if question.user_id is not None and question.user_id != user.pk:
        raise CannotForward
    question.user = user
    question.answer_status = Question.Status.FORWARDED
    question.save(update_fields=["user", "answer_status"])
    item, _ = TeacherQuestion.objects.get_or_create(question=question)
    return item


def _local_now(user: User, now: datetime.datetime) -> datetime.datetime:
    learner = LearnerSettings.objects.filter(user=user).first()
    zone = learner.timezone if learner else "America/New_York"
    try:
        tz = zoneinfo.ZoneInfo(zone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        tz = zoneinfo.ZoneInfo("UTC")
    return now.astimezone(tz)


def quiet_time(local: datetime.datetime) -> bool:
    """שבת or יום טוב, or the afternoon before one (like the daily reminder)."""
    if is_rest_day(local.date()):
        return True
    tomorrow = local.date() + datetime.timedelta(days=1)
    return is_rest_day(tomorrow) and local.hour >= settings.REMINDER_EREV_LATEST_HOUR


def answer_email(item: TeacherQuestion, user: User) -> EmailMultiAlternatives | None:
    if item.answer_recording_id is None:
        return None
    lesson = lessons_by_id([item.answer_recording_id]).get(item.answer_recording_id)
    if lesson is None:
        return None
    seconds = (item.answer_start_ms or 0) // 1000
    url = (
        f"{settings.REMINDER_SITE_URL}{lesson_path(lesson)}"
        f"?t={seconds}&r={item.answer_recording_id}"
    )
    minutes, secs = divmod(seconds, 60)
    body = (
        f"You asked: {item.question.text}\n\n"
        f"One of our teachers answered it in a class: {lesson_label(lesson)}, "
        f"at {minutes}:{secs:02}.\n\nListen: {url}\n\nTanach Study"
    )
    return EmailMultiAlternatives(
        subject="Your question was answered in a class",
        body=body,
        from_email=settings.ASK_FROM_EMAIL,
        to=[user.email],
    )


@dataclass
class NotifyReport:
    sent: list[int] = field(default_factory=list)
    waiting: list[int] = field(default_factory=list)
    skipped: list[int] = field(default_factory=list)


def _default_sender() -> EmailSender:
    return SesSender() if settings.REMINDER_SENDER == "ses" else DjangoSender()


def send_teacher_answers(
    now: datetime.datetime, sender: EmailSender | None = None, dry_run: bool = False
) -> NotifyReport:
    report = NotifyReport()
    due = TeacherQuestion.objects.filter(
        status=TeacherQuestion.Status.ANSWERED,
        answer_recording__isnull=False,
        notified_at__isnull=True,
        question__user__isnull=False,
    ).select_related("question__user")
    for item in due:
        user = item.question.user
        assert user is not None
        if not user.is_active or not can_email(user):
            report.skipped.append(item.pk)
            continue
        if quiet_time(_local_now(user, now)):
            report.waiting.append(item.pk)
            continue
        message = answer_email(item, user)
        if message is None:
            report.skipped.append(item.pk)
            continue
        if dry_run:
            report.sent.append(item.pk)
            continue
        claimed = TeacherQuestion.objects.filter(
            pk=item.pk, notified_at__isnull=True
        ).update(notified_at=now)
        if not claimed:
            continue
        try:
            (sender or _default_sender()).send(message)
        except Exception:
            logger.exception("teacher answer email %s failed", item.pk)
            TeacherQuestion.objects.filter(pk=item.pk).update(notified_at=None)
            continue
        report.sent.append(item.pk)
    return report


def whatsapp_reply(result: AskResult) -> str:
    """Ask's answer as one WhatsApp message (spec 52: replies carry the Listen link)."""
    if result.kind == "no_match" or not result.listen:
        return (
            "No class answers this yet. You can send it to our teachers from "
            f"{settings.REMINDER_SITE_URL}/ask/"
        )
    first = result.listen[0]
    lines = []
    if result.body:
        lines += [result.body, f"({result.label})", ""]
    lines.append(f"Listen: {first.teacher}, {first.label}, {first.at}")
    lines.append(f"{settings.REMINDER_SITE_URL}{first.url}")
    return "\n".join(lines)
