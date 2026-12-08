"""What a learner's WhatsApp reply means, and what we do about it.

`parse_intent` reads English and Hebrew: "done", "סיימתי" or a check mark marks
today's perakim learned; "stop" or "עצור" turns the messages off; "help"; and
anything longer than three words is a *question*, stored for Ask (spec 52).

`handle_message` is the whole reply path, called by the webhook:

* a number that is not a learner's is answered generically and only a salted hash
  of it is kept (never the text);
* on Shabbat and yom tov (the learner's own calendar and time zone) the message
  is stored and not answered until it is over (`answer_pending`, run by
  `send_daily_whatsapp`). STOP is the one thing done at once, so a request to
  stop is honoured right away; its confirmation waits.
"""

import datetime
import re
import zoneinfo
from dataclasses import dataclass

from django.conf import settings
from django.utils import timezone

from tssite.catalog.api import lesson_label, lessons_by_id
from tssite.progress.api import (
    LearnerSettings,
    is_rest_day,
    learned_unit_ids_between,
    mark_learned,
    streak_for,
)
from tssite.reminders.models import Channel, InboundMessage
from tssite.reminders.whatsapp import WhatsAppSender, hash_number, normalize_number
from tssite.schedules.api import (
    DayKind,
    Schedule,
    active_schedules_for,
    local_today,
    paused_days,
    schedule_day,
    valid_timezone,
)

Intent = InboundMessage.Intent

_DONE = {
    "done",
    "dun",
    "finished",
    "learned",
    "סיימתי",
    "סיימנו",
    "סיים",
    "✅",
    "✔",
    "✔️",
    "☑️",
}
_STOP = {"stop", "stop all", "unsubscribe", "cancel", "end", "עצור", "הפסק", "תפסיק"}
_HELP = {"help", "?", "עזרה", "עזור", "מה"}
_STRIP = re.compile(r"[\s.!,;:\u200e\u200f]+")


def parse_intent(body: str) -> str:
    """done | stop | help | question | unknown, from the text of a reply."""
    text = body.strip().lower()
    squeezed = _STRIP.sub(" ", text).strip()
    if squeezed in _STOP or _STRIP.sub("", text) in _STOP:
        return Intent.STOP
    if squeezed in _DONE or _STRIP.sub("", text) in _DONE:
        return Intent.DONE
    if squeezed in _HELP:
        return Intent.HELP
    if len(squeezed.split()) > 3:
        return Intent.QUESTION
    return Intent.UNKNOWN


@dataclass(frozen=True)
class Reply:
    intent: str
    text: str | None  # None: nothing to say now (Shabbat, or a stored question)
    user_id: int | None


def _site() -> str:
    return settings.REMINDER_SITE_URL


def _hebrew(body: str) -> bool:
    return bool(re.search(r"[\u05d0-\u05ea]", body))


HELP = (
    "Reply *done* after you learn and I'll mark today's perakim learned. "
    "Reply *stop* to turn these messages off. Settings: {site}/accounts/reminders/"
)
HELP_HE = "השיבו *סיימתי* אחרי הלימוד, או *עצור* כדי להפסיק. הגדרות: {site}/accounts/reminders/"


def merge_labels(labels: list[str]) -> str:
    """ "Yehoshua 3", "Yehoshua 4" -> "Yehoshua 3–4"."""
    merged: list[tuple[str, int, int]] = []
    plain: list[str] = []
    for label in labels:
        match = re.match(r"^(.*\D) (\d+)$", label)
        if not match:
            plain.append(label)
            continue
        book, number = match[1], int(match[2])
        if merged and merged[-1][0] == book and merged[-1][2] + 1 == number:
            merged[-1] = (book, merged[-1][1], number)
        else:
            merged.append((book, number, number))
    parts = [
        f"{book} {start}" if start == end else f"{book} {start}–{end}"
        for book, start, end in merged
    ]
    return ", ".join(parts + plain)


def _zone(learner: LearnerSettings) -> str:
    return learner.timezone if valid_timezone(learner.timezone) else "UTC"


def _lesson_day(learner: LearnerSettings, local: datetime.date) -> datetime.date:
    """The day whose lessons "done" means: today, or on a rest day the last
    learning day before it."""
    day = local
    for _ in range(4):
        if not is_rest_day(day):
            return day
        day -= datetime.timedelta(days=1)
    return local


def _mark_today(
    learner: LearnerSettings, now: datetime.datetime, day: datetime.date
) -> str:
    """Mark the perakim of `day` learned (not ones already marked that day) and say so."""
    user = learner.user
    owned = (
        Schedule.objects.personal()
        .filter(owner=user, active=True)
        .order_by("-created_at")
        .first()
    )
    zone = _zone(learner)
    tz = zoneinfo.ZoneInfo(zone)
    start = datetime.datetime.combine(day, datetime.time.min, tzinfo=tz)
    end = start + datetime.timedelta(days=1)
    labels: list[str] = []
    marked = 0
    streak = 0
    for kept in active_schedules_for(user, owned):
        schedule = kept.schedule
        pauses = list(schedule.schedulepause_set.all())
        calendar = learner.calendar if kept.followed else schedule.calendar
        plan = schedule_day(schedule, day, pauses, None, calendar)
        if plan.kind != DayKind.LEARN:
            continue
        steps = [s for s in plan.steps if s.recording_ids]
        already = learned_unit_ids_between(user, [s.unit_id for s in steps], start, end)
        by_id = lessons_by_id(s.recording_ids[0] for s in steps)
        for step in steps:
            lesson = by_id.get(step.recording_ids[0])
            if lesson is not None:
                labels.append(lesson_label(lesson))
            if step.unit_id in already:
                continue
            if mark_learned(user, step.recording_ids[0], day, now) is not None:
                marked += 1
        streak = max(streak, streak_for(user, day, paused_days(pauses)).current)
    if not labels:
        return "There's nothing to mark today. Enjoy the rest! 🌿"
    done = merge_labels(labels)
    days = f"{streak} day{'s' if streak != 1 else ''}"
    if marked == 0:
        return f"Already marked: {done}. Streak {days}."
    return f"Marked: {done}. Streak {days}."


def _answer(
    learner: LearnerSettings, intent: str, body: str, now: datetime.datetime
) -> str:
    local = local_today(_zone(learner), now)
    if intent == Intent.DONE:
        return _mark_today(learner, now, _lesson_day(learner, local))
    if intent == Intent.STOP:
        return (
            "You're unsubscribed from Tanach Study's WhatsApp messages. You can "
            f"turn them back on any time at {_site()}/accounts/reminders/. "
            "השליחה הופסקה."
        )
    if intent == Intent.QUESTION:
        return (
            "Thank you for your question! I can't answer questions here yet, but "
            "I've kept it. For now, the perek's page has the text and every class: "
            f"{_site()}/accounts/today/"
        )
    return (HELP_HE if _hebrew(body) else HELP).format(site=_site())


def _resting(learner: LearnerSettings, now: datetime.datetime) -> bool:
    return is_rest_day(local_today(_zone(learner), now))


def handle_message(
    number: str,
    body: str,
    now: datetime.datetime,
    sender: WhatsAppSender,
    *,
    channel: str = Channel.WHATSAPP,
) -> Reply:
    """One text from a phone: record it, act on it, answer it."""
    normalized = normalize_number(number)
    if normalized is None:
        return Reply(Intent.UNKNOWN, None, None)
    learner = (
        LearnerSettings.objects.filter(whatsapp_number=normalized, user__is_active=True)
        .select_related("user")
        .first()
    )
    if learner is None:
        # A stranger: keep a salted hash and nothing they wrote
        InboundMessage.objects.create(
            channel=channel,
            from_number_hash=hash_number(normalized),
            parsed_intent=Intent.UNKNOWN,
            handled_at=now,
        )
        text = (
            "This number isn't linked to a Tanach Study account. Turn on WhatsApp "
            f"messages at {_site()}/accounts/reminders/ to link it."
        )
        sender.send_text(normalized, text)
        return Reply(Intent.UNKNOWN, text, None)
    intent = parse_intent(body)
    message = InboundMessage.objects.create(
        channel=channel,
        user=learner.user,
        body=body[:2000],
        parsed_intent=intent,
        created_at=now,
    )
    if intent == Intent.STOP:
        # Honoured at once, even on Shabbat; only the confirmation waits
        LearnerSettings.objects.filter(pk=learner.pk).update(whatsapp_enabled=False)
    if _resting(learner, now):
        return Reply(intent, None, learner.user.pk)
    text = _answer(learner, intent, body, now)
    sender.send_text(normalized, text)
    InboundMessage.objects.filter(pk=message.pk).update(handled_at=now)
    return Reply(intent, text, learner.user.pk)


def answer_pending(now: datetime.datetime, sender: WhatsAppSender) -> int:
    """Answer the messages that arrived on a rest day, once it is over. Returns
    how many were answered."""
    answered = 0
    pending = InboundMessage.objects.filter(
        channel=Channel.WHATSAPP, handled_at__isnull=True, user__isnull=False
    ).select_related("user")
    for message in pending:
        learner = LearnerSettings.objects.filter(user=message.user).first()
        if learner is None or not learner.whatsapp_number or _resting(learner, now):
            continue
        text = _answer(learner, message.parsed_intent, message.body, now)
        sender.send_text(learner.whatsapp_number, text)
        InboundMessage.objects.filter(pk=message.pk).update(handled_at=now)
        answered += 1
    return answered


def prune_bodies(now: datetime.datetime | None = None) -> int:
    """Empty the text of inbound messages older than MESSAGE_RETENTION_DAYS; the
    row (intent, time) stays as a count."""
    cutoff = (now or timezone.now()) - datetime.timedelta(
        days=settings.MESSAGE_RETENTION_DAYS
    )
    return (
        InboundMessage.objects.filter(created_at__lt=cutoff)
        .exclude(body="")
        .update(body="")
    )


def reply_for(
    learner: LearnerSettings, intent: str, body: str, now: datetime.datetime
) -> str:
    """The answer to a reply on any channel (SMS and Telegram use it too, spec 75)."""
    return _answer(learner, intent, body, now)


def resting(learner: LearnerSettings, now: datetime.datetime) -> bool:
    """Whether it is Shabbat or yom tov where the learner is."""
    return _resting(learner, now)
