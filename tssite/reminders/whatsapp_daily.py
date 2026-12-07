"""Who gets a WhatsApp message now, and sending it once a day.

`send_due_whatsapp(now)` is what `manage.py send_daily_whatsapp` runs every 15
minutes, like the daily email (`daily.py`) and with the same rules: the learner's
own time (`whatsapp_time`) and time zone, the Friday-noon cutoff, one a day
(`last_whatsapp_on`, claimed before sending and released if it fails), nothing on
Shabbat, yom tov, a pause or before the start. On top of those:

* it needs `WHATSAPP_ENABLED` and a *verified* number the learner switched on;
* `WHATSAPP_DAILY_CAP` stops a run after that many messages (each one is billed);
* every attempt is an `OutboundMessage` row, whose status the webhook updates
  (sent, delivered, read, failed).
"""

import datetime
import logging

from django.conf import settings

from tssite.progress.api import LearnerSettings, is_rest_day
from tssite.reminders.compose import perakim
from tssite.reminders.daily import RunReport, local_now
from tssite.reminders.inbound import merge_labels
from tssite.reminders.models import Channel, OutboundMessage
from tssite.reminders.whatsapp import WhatsAppSender
from tssite.schedules.api import DayKind, Schedule, schedule_day

logger = logging.getLogger(__name__)


def whatsapp_send_time(learner: LearnerSettings, day: datetime.date) -> datetime.time:
    chosen = learner.whatsapp_time
    latest = datetime.time(settings.REMINDER_EREV_LATEST_HOUR, 0)
    if is_rest_day(day + datetime.timedelta(days=1)) and chosen > latest:
        return latest
    return chosen


def _in_window(learner: LearnerSettings, local: datetime.datetime) -> bool:
    start = datetime.datetime.combine(
        local.date(), whatsapp_send_time(learner, local.date()), tzinfo=local.tzinfo
    )
    end = start + datetime.timedelta(hours=settings.REMINDER_WINDOW_HOURS)
    return start <= local < end


def _claim(learner: LearnerSettings, day: datetime.date) -> bool:
    queryset = LearnerSettings.objects.filter(pk=learner.pk)
    previous = learner.last_whatsapp_on
    queryset = (
        queryset.filter(last_whatsapp_on=previous)
        if previous is not None
        else queryset.filter(last_whatsapp_on__isnull=True)
    )
    return queryset.update(last_whatsapp_on=day) == 1


def send_due_whatsapp(
    now: datetime.datetime,
    sender: WhatsAppSender,
    dry_run: bool = False,
) -> RunReport:
    report = RunReport()
    cap = settings.WHATSAPP_DAILY_CAP
    learners = LearnerSettings.objects.filter(
        whatsapp_enabled=True,
        whatsapp_opt_in_at__isnull=False,
        user__is_active=True,
    ).exclude(whatsapp_number="")
    for learner in learners.select_related("user"):
        local = local_now(learner, now)
        day = local.date()
        if learner.last_whatsapp_on == day:
            report.skip("already sent today")
            continue
        if not _in_window(learner, local):
            report.skip("not their time")
            continue
        schedule = (
            Schedule.objects.personal()
            .filter(owner=learner.user, active=True)
            .order_by("-created_at")
            .first()
        )
        if schedule is None:
            report.skip("no schedule")
            continue
        plan = schedule_day(schedule, day, list(schedule.schedulepause_set.all()))
        if plan.kind != DayKind.LEARN:
            report.skip(f"no class today ({plan.kind.value})")
            continue
        labels = [p.label for p in perakim(plan.steps)]
        if not labels:
            report.skip("nothing to send")
            continue
        if len(report.sent) + len(report.failed) >= cap:
            report.skip("daily cap reached")
            continue
        if dry_run:
            report.sent.append(learner.whatsapp_number)
            continue
        previous = learner.last_whatsapp_on
        if not _claim(learner, day):
            report.skip("already sent today")
            continue
        params = (
            merge_labels(labels),
            f"{settings.REMINDER_SITE_URL}/accounts/today/",
        )
        message = OutboundMessage.objects.create(
            user=learner.user,
            channel=Channel.WHATSAPP,
            kind=OutboundMessage.Kind.DAILY,
            day=day,
        )
        try:
            provider_id = sender.send_template(
                learner.whatsapp_number, settings.WHATSAPP_DAILY_TEMPLATE, params
            )
        except Exception as error:
            logger.exception("WhatsApp to user %s failed", learner.user.pk)
            LearnerSettings.objects.filter(pk=learner.pk).update(
                last_whatsapp_on=previous
            )
            OutboundMessage.objects.filter(pk=message.pk).update(
                status=OutboundMessage.Status.FAILED, error=str(error)[:500]
            )
            report.failed.append(learner.whatsapp_number)
            continue
        OutboundMessage.objects.filter(pk=message.pk).update(
            status=OutboundMessage.Status.SENT, provider_id=provider_id
        )
        report.sent.append(learner.whatsapp_number)
    return report


def apply_status(provider_id: str, status: str) -> None:
    """A delivery receipt from the webhook (it can arrive in any order, so a
    "sent" never overwrites "delivered" or "read")."""
    order = {"sent": 1, "delivered": 2, "read": 3}
    wanted = {"failed": OutboundMessage.Status.FAILED}
    new = wanted.get(status) or {
        1: OutboundMessage.Status.SENT,
        2: OutboundMessage.Status.DELIVERED,
        3: OutboundMessage.Status.READ,
    }.get(order.get(status, 0))
    if new is None:
        return
    row = OutboundMessage.objects.filter(
        channel=Channel.WHATSAPP, provider_id=provider_id
    ).first()
    if row is None:
        return
    rank = {"queued": 0, "sent": 1, "delivered": 2, "read": 3, "failed": 0}
    if new != OutboundMessage.Status.FAILED and rank[row.status] >= rank[new]:
        return
    OutboundMessage.objects.filter(pk=row.pk).update(status=new)
