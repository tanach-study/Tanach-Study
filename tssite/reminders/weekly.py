"""'Your week in Tanach': a short email on Sunday morning (spec 25).

`send_due_weekly(now)` is what `manage.py send_weekly_email` runs every 15
minutes. A learner is due when:

- they turned the weekly email on, their account is active and the address is
  verified (the same rule as the daily email);
- it is their local Sunday at WEEKLY_EMAIL_HOUR or up to REMINDER_WINDOW_HOURS
  after it. If Sunday is a yom tov the day is the next weekday that is not
  Shabbat or yom tov, so nothing is ever sent on a rest day;
- they have not had one this week (`LearnerSettings.last_weekly_email_on` is on
  or after this week's Sunday).

It reports the week that just ended, local Sunday to Saturday: perakim marked
learned and minutes listened (the same `week_totals` "My learning" shows), the
streak with the week's days (Shabbat and yom tov never break it), the next
lesson of the learner's schedule and one encouraging line. It never compares
a learner with anyone else.

A learner with nothing that week gets no email, except once: after four weeks
with nothing a single "we saved your place" note goes out, and then nothing
more until they learn again. That note is an `OutboundMessage` with
`provider_id="saved-place"`, so no new column is needed.
"""

import datetime
import logging
from dataclasses import dataclass

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from tssite.progress.api import (
    LearnerSettings,
    is_rest_day,
    last_counted_day,
    streak_for,
    sunday_of,
    week_starting,
    week_totals,
)
from tssite.reminders.compose import Perek, perakim, unsubscribe_url
from tssite.reminders.daily import RunReport, can_email, local_now
from tssite.reminders.models import Channel, OutboundMessage
from tssite.reminders.senders import EmailSender, default_sender
from tssite.schedules.api import DayKind, Schedule, paused_days, schedule_day

logger = logging.getLogger(__name__)

SAVED_PLACE = "saved-place"
# Weeks of nothing before the one "we saved your place" note
QUIET_WEEKS = 4
DAY_LETTERS = ("א", "ב", "ג", "ד", "ה", "ו", "ש")  # Sunday to Shabbat

ENCOURAGEMENT = (
    "Every perek counts. Thank you for learning this week.",
    "Slowly and steadily, you are learning Torah. Keep going.",
    "A little each day adds up to a lot.",
    "Your learning is a gift to you. May it grow.",
)
QUIET_WEEK = (
    "A quieter week. Whenever you are ready, your place is waiting.",
    "No pressure: the next perek is right where you left it.",
)


@dataclass(frozen=True)
class Day:
    letter: str
    state: str  # "learned", "rest" or "open"


def send_day(local_day: datetime.date) -> datetime.date:
    """The day this week's email goes out: Sunday, or the next day that is not
    Shabbat or a yom tov."""
    day = sunday_of(local_day)
    while is_rest_day(day):
        day += datetime.timedelta(days=1)
    return day


def in_window(local: datetime.datetime) -> bool:
    start = datetime.datetime.combine(
        local.date(), datetime.time(settings.WEEKLY_EMAIL_HOUR, 0), tzinfo=local.tzinfo
    )
    return (
        start
        <= local
        < start + datetime.timedelta(hours=settings.REMINDER_WINDOW_HOURS)
    )


def listened(seconds: int) -> str:
    """'3 h 10 m', '45 m', or '' for under a minute."""
    minutes = seconds // 60
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} h {rest} m"
    if hours:
        return f"{hours} h"
    return f"{rest} m" if rest else ""


def _next_lesson(schedule: Schedule | None, today: datetime.date) -> list[Perek]:
    """What the learner's schedule has next, from today on."""
    if schedule is None:
        return []
    pauses = list(schedule.schedulepause_set.all())
    for ahead in range(21):
        plan = schedule_day(schedule, today + datetime.timedelta(days=ahead), pauses)
        if plan.kind == DayKind.LEARN:
            return perakim(plan.steps)
        if plan.kind == DayKind.FINISHED:
            break
    return []


def weekly_email(
    learner: LearnerSettings,
    today: datetime.date,
    saved_place: bool = False,
) -> EmailMultiAlternatives | None:
    """The email for the week before `today`'s, or None if there is nothing to say."""
    user = learner.user
    sunday = sunday_of(today) - datetime.timedelta(days=7)
    totals = week_totals(user, sunday)
    schedule = (
        Schedule.objects.personal()
        .filter(owner=user, active=True)
        .order_by("-created_at")
        .first()
    )
    pauses = paused_days(schedule.schedulepause_set.all()) if schedule else set()
    streak = streak_for(user, today, pauses)
    site = settings.REMINDER_SITE_URL
    unsubscribe = f"{unsubscribe_url(learner)}?list=weekly"
    days = [
        Day(
            DAY_LETTERS[(day.weekday() + 1) % 7],
            "learned" if counted else "rest" if rest else "open",
        )
        for day, counted, rest in week_starting(user, sunday)
    ]
    week_number = sunday.isocalendar().week
    nxt = _next_lesson(schedule, today)
    if saved_place:
        subject = "We saved your place in Tanach"
        line = QUIET_WEEK[week_number % len(QUIET_WEEK)]
    else:
        count = totals.perakim
        subject = (
            f"Your week in Tanach: {count} {'perek' if count == 1 else 'perakim'}"
            if count
            else "Your week in Tanach"
        )
        time = listened(totals.listened_seconds)
        if time:
            subject += f", {time}"
        line = ENCOURAGEMENT[week_number % len(ENCOURAGEMENT)]
    context = {
        "name": user.first_name or user.get_username(),
        "saved_place": saved_place,
        "perakim": totals.perakim,
        "perek_word": "perek" if totals.perakim == 1 else "perakim",
        "listened": listened(totals.listened_seconds),
        "days": totals.days,
        "streak": streak.current,
        "week": days,
        "next": nxt,
        "line": line,
        "from": f"{sunday:%B} {sunday.day}",
        "to": f"{sunday + datetime.timedelta(days=6):%B} {(sunday + datetime.timedelta(days=6)).day}",
        "today_url": f"{site}/accounts/today/?source=weekly",
        "me_url": f"{site}/accounts/me/",
        "settings_url": f"{site}/accounts/reminders/",
        "unsubscribe_url": unsubscribe,
    }
    message = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string("reminders/weekly.txt", context),
        from_email=settings.REMINDER_FROM_EMAIL,
        to=[learner.user.email],
        headers={
            "List-Unsubscribe": f"<{unsubscribe}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    message.attach_alternative(
        render_to_string("reminders/weekly.html", context), "text/html"
    )
    return message


def _claim(learner: LearnerSettings, day: datetime.date) -> bool:
    previous = learner.last_weekly_email_on
    rows = LearnerSettings.objects.filter(pk=learner.pk)
    rows = (
        rows.filter(last_weekly_email_on=previous)
        if previous is not None
        else rows.filter(last_weekly_email_on__isnull=True)
    )
    return rows.update(last_weekly_email_on=day) == 1


def _release(learner: LearnerSettings, previous: datetime.date | None) -> None:
    LearnerSettings.objects.filter(pk=learner.pk).update(last_weekly_email_on=previous)


def _quiet_for_weeks(learner: LearnerSettings, today: datetime.date) -> bool | None:
    """True if the learner has had nothing for QUIET_WEEKS and not yet had the
    "saved your place" note; False if the note is already sent; None if they
    have never learned (nothing to save)."""
    last = last_counted_day(learner.user)
    if last is None:
        return None
    first_quiet_sunday = sunday_of(today) - datetime.timedelta(weeks=QUIET_WEEKS)
    if last >= first_quiet_sunday:
        return None
    sent = OutboundMessage.objects.filter(
        user=learner.user,
        kind=OutboundMessage.Kind.WEEKLY,
        provider_id=SAVED_PLACE,
        day__gt=last,
    ).exists()
    return not sent


def send_due_weekly(
    now: datetime.datetime,
    sender: EmailSender | None = None,
    dry_run: bool = False,
) -> RunReport:
    report = RunReport()
    sender = sender or default_sender()
    learners = LearnerSettings.objects.filter(
        weekly_email_enabled=True, user__is_active=True
    ).select_related("user")
    for learner in learners:
        local = local_now(learner, now)
        day = local.date()
        week_start = sunday_of(day)
        if (
            learner.last_weekly_email_on is not None
            and learner.last_weekly_email_on >= week_start
        ):
            report.skip("already sent this week")
            continue
        if day != send_day(day) or not in_window(local):
            report.skip("not their day")
            continue
        if not can_email(learner.user):
            report.skip("no verified email")
            continue
        totals = week_totals(learner.user, week_start - datetime.timedelta(days=7))
        saved_place = False
        if totals.perakim == 0 and totals.days == 0:
            quiet = _quiet_for_weeks(learner, day)
            if quiet is None:
                report.skip("nothing this week")
                continue
            if not quiet:
                report.skip("place already saved")
                continue
            saved_place = True
        message = weekly_email(learner, day, saved_place=saved_place)
        if message is None:
            report.skip("nothing to send")
            continue
        if dry_run:
            report.sent.append(learner.user.email)
            continue
        previous = learner.last_weekly_email_on
        if not _claim(learner, day):
            report.skip("already sent this week")
            continue
        try:
            sender.send(message)
        except Exception:
            logger.exception("weekly email to user %s failed", learner.user.pk)
            _release(learner, previous)
            report.failed.append(learner.user.email)
            continue
        OutboundMessage.objects.create(
            user=learner.user,
            channel=Channel.EMAIL,
            kind=OutboundMessage.Kind.WEEKLY,
            day=day,
            provider_id=SAVED_PLACE if saved_place else "",
            status=OutboundMessage.Status.SENT,
        )
        report.sent.append(learner.user.email)
    return report
