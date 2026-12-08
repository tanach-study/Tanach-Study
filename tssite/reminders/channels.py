"""The daily text on SMS and Telegram (spec 75), with one set of rules.

`send_due_texts(channel, now, send)` is what `manage.py send_daily_messages
--channel sms|telegram` runs every 15 minutes, next to the email and WhatsApp,
with the same rules as `whatsapp_daily.py`: the learner's own time and time zone
(earlier before Shabbat and yom tov), one a day (`last_sms_on` /
`last_telegram_on`, claimed before sending and released if it fails), nothing on
Shabbat, yom tov, a pause or before the start, a per-run cost cap, and an
`OutboundMessage` row for every attempt.

`handle_text(channel, learner, body, now, send)` is the reply path both webhooks
share: STOP is honoured at once (even on Shabbat), everything else is answered
only once the rest day is over (`answer_waiting`).
"""

import datetime
import logging
from collections.abc import Callable
from dataclasses import dataclass

from django.conf import settings
from django.db.models import Q, QuerySet

from tssite.progress.api import LearnerSettings, is_rest_day
from tssite.reminders.compose import perakim
from tssite.reminders.daily import RunReport, local_now
from tssite.reminders.inbound import merge_labels, parse_intent, reply_for, resting
from tssite.reminders.models import Channel, InboundMessage, OutboundMessage
from tssite.schedules.api import DayKind, Schedule, schedule_day

logger = logging.getLogger(__name__)

# Send `text` to `address` (an E.164 number or a Telegram chat id); the provider id
type Send = Callable[[str, str], str]


@dataclass(frozen=True)
class ChannelFields:
    """Which LearnerSettings fields a channel uses."""

    address: str
    enabled: str
    time: str
    last: str
    linked: Q
    cap: Callable[[], int]


FIELDS: dict[str, ChannelFields] = {
    Channel.SMS: ChannelFields(
        address="sms_number",
        enabled="sms_enabled",
        time="sms_time",
        last="last_sms_on",
        linked=Q(sms_opt_in_at__isnull=False) & ~Q(sms_number=""),
        cap=lambda: int(settings.SMS_DAILY_CAP),
    ),
    Channel.TELEGRAM: ChannelFields(
        address="telegram_chat_id",
        enabled="telegram_enabled",
        time="telegram_time",
        last="last_telegram_on",
        linked=~Q(telegram_chat_id=""),
        cap=lambda: int(settings.TELEGRAM_DAILY_CAP),
    ),
}


def daily_text(labels: list[str], channel: str) -> str:
    """Short on purpose: an SMS in Hebrew is UCS-2 (70 characters a segment), so
    the daily text is English with the perek names."""
    link = f"{settings.REMINDER_SITE_URL}/accounts/today/"
    if channel == Channel.SMS:
        return (
            f"Tanach Study today: {merge_labels(labels)}. {link} "
            "Reply DONE when learned, STOP to end."
        )
    return (
        f"Today: {merge_labels(labels)}\n{link}\n"
        "Reply done when you've learned it, or stop to turn these off."
    )


def _send_time(
    learner: LearnerSettings, fields: ChannelFields, day: datetime.date
) -> datetime.time:
    chosen: datetime.time = getattr(learner, fields.time)
    latest = datetime.time(settings.REMINDER_EREV_LATEST_HOUR, 0)
    if is_rest_day(day + datetime.timedelta(days=1)) and chosen > latest:
        return latest
    return chosen


def _in_window(
    learner: LearnerSettings, fields: ChannelFields, local: datetime.datetime
) -> bool:
    start = datetime.datetime.combine(
        local.date(), _send_time(learner, fields, local.date()), tzinfo=local.tzinfo
    )
    end = start + datetime.timedelta(hours=settings.REMINDER_WINDOW_HOURS)
    return start <= local < end


def _claim(learner: LearnerSettings, fields: ChannelFields, day: datetime.date) -> bool:
    previous = getattr(learner, fields.last)
    rows: QuerySet[LearnerSettings] = LearnerSettings.objects.filter(pk=learner.pk)
    rows = (
        rows.filter(**{fields.last: previous})
        if previous is not None
        else rows.filter(**{f"{fields.last}__isnull": True})
    )
    return rows.update(**{fields.last: day}) == 1


def send_due_texts(
    channel: str, now: datetime.datetime, send: Send, dry_run: bool = False
) -> RunReport:
    fields = FIELDS[channel]
    report = RunReport()
    learners = (
        LearnerSettings.objects.filter(fields.linked, user__is_active=True)
        .filter(**{fields.enabled: True})
        .select_related("user")
    )
    for learner in learners:
        address: str = getattr(learner, fields.address)
        local = local_now(learner, now)
        day = local.date()
        if getattr(learner, fields.last) == day:
            report.skip("already sent today")
            continue
        if not _in_window(learner, fields, local):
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
        if len(report.sent) + len(report.failed) >= fields.cap():
            report.skip("daily cap reached")
            continue
        if dry_run:
            report.sent.append(address)
            continue
        previous = getattr(learner, fields.last)
        if not _claim(learner, fields, day):
            report.skip("already sent today")
            continue
        message = OutboundMessage.objects.create(
            user=learner.user, channel=channel, kind=OutboundMessage.Kind.DAILY, day=day
        )
        try:
            provider_id = send(address, daily_text(labels, channel))
        except Exception as error:
            logger.exception("%s to user %s failed", channel, learner.user.pk)
            LearnerSettings.objects.filter(pk=learner.pk).update(
                **{fields.last: previous}
            )
            OutboundMessage.objects.filter(pk=message.pk).update(
                status=OutboundMessage.Status.FAILED, error=str(error)[:500]
            )
            report.failed.append(address)
            continue
        OutboundMessage.objects.filter(pk=message.pk).update(
            status=OutboundMessage.Status.SENT, provider_id=provider_id
        )
        report.sent.append(address)
    return report


def channel_reply(
    channel: str,
    learner: LearnerSettings,
    intent: str,
    body: str,
    now: datetime.datetime,
) -> str:
    """The answer, with this channel's own STOP and HELP wording (SMS HELP carries
    what US carriers require: the program, a contact, rates and how to stop)."""
    site = settings.REMINDER_SITE_URL
    name = "text messages" if channel == Channel.SMS else "Telegram messages"
    if intent == InboundMessage.Intent.STOP:
        return (
            f"Tanach Study: you won't get more {name}. Turn them back on at "
            f"{site}/accounts/reminders/"
        )
    if intent == InboundMessage.Intent.HELP:
        if channel == Channel.SMS:
            return (
                "Tanach Study daily perek: 1 msg/day on learning days. Reply DONE "
                f"to mark it learned, STOP to end. Msg&data rates may apply. "
                f"Help: {site}/contact/"
            )
        return (
            "Reply done after you learn and I'll mark today's perakim learned. "
            f"Reply stop to turn these off. Settings: {site}/accounts/reminders/"
        )
    return reply_for(learner, intent, body, now)


def stop_channel(channel: str, learner: LearnerSettings) -> None:
    fields = FIELDS[channel]
    LearnerSettings.objects.filter(pk=learner.pk).update(**{fields.enabled: False})


def handle_text(
    channel: str,
    learner: LearnerSettings,
    body: str,
    now: datetime.datetime,
    send: Send,
) -> str | None:
    """One reply from a linked learner: record it, act on it, answer it (not on
    Shabbat or yom tov, except that STOP is honoured at once)."""
    fields = FIELDS[channel]
    intent = parse_intent(body)
    message = InboundMessage.objects.create(
        channel=channel,
        user=learner.user,
        body=body[:2000],
        parsed_intent=intent,
        created_at=now,
    )
    if intent == InboundMessage.Intent.STOP:
        stop_channel(channel, learner)
    if resting(learner, now):
        return None
    text = channel_reply(channel, learner, intent, body, now)
    send(getattr(learner, fields.address), text)
    InboundMessage.objects.filter(pk=message.pk).update(handled_at=now)
    return text


def answer_waiting(channel: str, now: datetime.datetime, send: Send) -> int:
    """Answer the replies that came in on a rest day, once it is over."""
    fields = FIELDS[channel]
    answered = 0
    pending = InboundMessage.objects.filter(
        channel=channel, handled_at__isnull=True, user__isnull=False
    ).select_related("user")
    for message in pending:
        learner = LearnerSettings.objects.filter(user=message.user).first()
        if learner is None or resting(learner, now):
            continue
        address: str = getattr(learner, fields.address)
        if not address:
            continue
        send(
            address,
            channel_reply(channel, learner, message.parsed_intent, message.body, now),
        )
        InboundMessage.objects.filter(pk=message.pk).update(handled_at=now)
        answered += 1
    return answered


def link_telegram(user_id: int, chat_id: str) -> LearnerSettings | None:
    """Link a Telegram chat to a learner (from a verified /start token). A chat
    belongs to one learner: any earlier owner of it is unlinked."""
    learner = LearnerSettings.objects.filter(
        user_id=user_id, user__is_active=True
    ).first()
    if learner is None:
        return None
    LearnerSettings.objects.filter(telegram_chat_id=chat_id).exclude(
        pk=learner.pk
    ).update(telegram_chat_id="", telegram_enabled=False)
    learner.telegram_chat_id = chat_id
    learner.telegram_enabled = True
    learner.save(update_fields=["telegram_chat_id", "telegram_enabled"])
    return learner
