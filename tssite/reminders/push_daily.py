"""Who gets a daily push now, and sending it once a day per device (spec 70).

`send_due_push(now, sender)` is what `manage.py send_daily_push` runs every 15
minutes, next to the daily email and WhatsApp, with the same rules: the
learner's reminder time and time zone (earlier before Shabbat and yom tov), one a
day (`Device.last_push_on`, claimed before sending and released if it fails),
and nothing on Shabbat, yom tov, a pause or before the start: the schedule's day
must be a learning day. A dead token switches the device off.
"""

import datetime
import logging

from django.conf import settings
from django.contrib.auth.models import User

from tssite.progress.api import Device, LearnerSettings
from tssite.reminders.compose import perakim
from tssite.reminders.daily import RunReport, in_window, local_now
from tssite.reminders.inbound import merge_labels
from tssite.reminders.push import DeviceGone, PushMessage, PushSender
from tssite.schedules.api import DayKind, Schedule, schedule_day

logger = logging.getLogger(__name__)

TODAY_PATH = "/accounts/today/?source=push"


def _schedule(user: User) -> Schedule | None:
    return (
        Schedule.objects.personal()
        .filter(owner=user, active=True)
        .order_by("-created_at")
        .first()
    )


def today_message(user: User, day: datetime.date) -> PushMessage | None:
    """What today's push says, or None when there is nothing to learn today
    (Shabbat, yom tov, a pause, no schedule)."""
    schedule = _schedule(user)
    if schedule is None:
        return None
    plan = schedule_day(schedule, day, list(schedule.schedulepause_set.all()))
    if plan.kind != DayKind.LEARN:
        return None
    labels = [p.label for p in perakim(plan.steps)]
    if not labels:
        return None
    return PushMessage(
        title=f"Today: {merge_labels(labels)}",
        body="Tap to listen. Mark it learned when you're done.",
        url=TODAY_PATH,
    )


def latest_for(user: User, now: datetime.datetime) -> PushMessage:
    """What a browser shows when a (payload-less) Web Push arrives."""
    learner = LearnerSettings.objects.filter(user=user).first()
    day = local_now(learner, now).date() if learner else now.date()
    return today_message(user, day) or PushMessage(
        title="Tanach Study", body="Your learning for today", url=TODAY_PATH
    )


def _claim(device: Device, day: datetime.date) -> bool:
    previous = device.last_push_on
    rows = Device.objects.filter(pk=device.pk)
    rows = (
        rows.filter(last_push_on=previous)
        if previous is not None
        else rows.filter(last_push_on__isnull=True)
    )
    return rows.update(last_push_on=day) == 1


def send_due_push(
    now: datetime.datetime, sender: PushSender, dry_run: bool = False
) -> RunReport:
    report = RunReport()
    devices = Device.objects.filter(enabled=True, user__is_active=True).select_related(
        "user"
    )
    learners = {
        row.user_id: row
        for row in LearnerSettings.objects.filter(user__in={d.user_id for d in devices})
    }
    messages: dict[tuple[int, datetime.date], PushMessage | None] = {}
    for device in devices:
        learner = learners.get(device.user_id)
        if learner is None:
            learner = LearnerSettings(user=device.user)
        local = local_now(learner, now)
        day = local.date()
        if device.last_push_on == day:
            report.skip("already sent today")
            continue
        if not in_window(learner, local):
            report.skip("not their time")
            continue
        key = (device.user_id, day)
        if key not in messages:
            messages[key] = today_message(device.user, day)
        message = messages[key]
        if message is None:
            report.skip("nothing to learn today")
            continue
        if len(report.sent) + len(report.failed) >= settings.PUSH_DAILY_CAP:
            report.skip("daily cap reached")
            continue
        label = f"{device.platform}:{device.pk}"
        if dry_run:
            report.sent.append(label)
            continue
        previous = device.last_push_on
        if not _claim(device, day):
            report.skip("already sent today")
            continue
        try:
            sender.send(device.platform, device.push_token, message)
        except DeviceGone:
            Device.objects.filter(pk=device.pk).update(enabled=False)
            report.skip("device gone (switched off)")
            continue
        except Exception:
            logger.exception("push to device %s failed", device.pk)
            Device.objects.filter(pk=device.pk).update(last_push_on=previous)
            report.failed.append(label)
            continue
        report.sent.append(label)
    return report
