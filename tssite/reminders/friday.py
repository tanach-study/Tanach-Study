"""The Friday-morning email of the week's printable packet (N2, J4a).

OFF. It needs `FRIDAY_PACKET_ENABLED`, the print center (`PRINT_CENTER_ENABLED`,
decision D-17: a rav approves the שמות הקודש table) and, to leave the server at
all, the daily email's sender (`REMINDERS_ENABLED` and SES). A learner opts in at
/accounts/reminders/ (`LearnerSettings.friday_packet_enabled`).

`send_due_friday_packets(now)` is what `manage.py send_friday_packet` runs every
15 minutes, next to the other two senders, and it reuses their sender, their
"can we email this address" rule and their run report. A learner is due when:

- they opted in, their account is active and the address is verified;
- it is their local send day (Friday, or the last day before it that is not
  Shabbat or a yom tov, so nothing is ever sent on a rest day) at
  FRIDAY_PACKET_HOUR or up to REMINDER_WINDOW_HOURS after it;
- they have not had this week's (`last_friday_packet_on` is before this
  week's Sunday);
- the schedules they keep have perakim this week (Sunday to Friday).

The email lists the week's perakim and gives each Nach perek's published
summaries, with every Name of God changed by `print_safe` (שמות הקודש), exactly
as the print center does, so the paper needs no גניזה. A button opens the full
printable packet (`/accounts/print/week/`).
"""

import datetime
import logging
from dataclasses import dataclass, field

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from tssite.catalog.api import lessons_by_id
from tssite.content.api import summaries_for_perek
from tssite.library.api import perek_name, print_safe, print_safe_english
from tssite.progress.api import LearnerSettings, is_rest_day, sunday_of
from tssite.reminders.compose import unsubscribe_url
from tssite.reminders.daily import RunReport, can_email, local_now
from tssite.reminders.models import Channel, OutboundMessage
from tssite.reminders.senders import EmailSender, default_sender
from tssite.schedules.api import (
    DayKind,
    Schedule,
    active_schedules_for,
    hebrew_date,
    schedule_day,
    track_of,
)

logger = logging.getLogger(__name__)

# Recorded on the OutboundMessage, so no new kind (and no choices migration) is needed
PROVIDER_ID = "friday-packet"
# Summaries are written for the perakim of these corpora
NACH_CORPORA = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


@dataclass(frozen=True)
class PacketPerek:
    label: str
    hebrew: str
    # (direction, paragraphs, credit line): the published summaries, Names changed
    summaries: tuple[tuple[str, tuple[str, ...], str], ...] = ()


@dataclass(frozen=True)
class PacketDay:
    label: str
    hebrew_date: str
    text: str


@dataclass
class Packet:
    days: list[PacketDay] = field(default_factory=list)
    perakim: list[PacketPerek] = field(default_factory=list)


def enabled() -> bool:
    """The whole feature: its own switch, and the print center it prints through."""
    return settings.FRIDAY_PACKET_ENABLED and settings.PRINT_CENTER_ENABLED


def send_day(local_day: datetime.date) -> datetime.date:
    """The day this week's packet goes out: the week's Friday, or the last day
    before it that is not Shabbat or a yom tov (so never on a rest day)."""
    day = sunday_of(local_day) + datetime.timedelta(days=5)
    while is_rest_day(day):
        day -= datetime.timedelta(days=1)
    return day


def in_window(local: datetime.datetime) -> bool:
    start = datetime.datetime.combine(
        local.date(),
        datetime.time(settings.FRIDAY_PACKET_HOUR, 0),
        tzinfo=local.tzinfo,
    )
    return (
        start
        <= local
        < start + datetime.timedelta(hours=settings.REMINDER_WINDOW_HOURS)
    )


def week_packet(learner: LearnerSettings, sunday: datetime.date) -> Packet:
    """What the learner's schedules have from `sunday` to Friday, with the
    published summaries of the Nach perakim (Names changed)."""
    owned = (
        Schedule.objects.personal()
        .filter(owner=learner.user, active=True)
        .order_by("-created_at")
        .first()
    )
    kept = active_schedules_for(learner.user, owned)
    packet = Packet()
    seen: set[tuple[str, str]] = set()
    for offset in range(6):
        day = sunday + datetime.timedelta(days=offset)
        labels: list[str] = []
        for entry in kept:
            schedule: Schedule = entry.schedule
            calendar = learner.calendar if entry.followed else schedule.calendar
            track = track_of(schedule.track)
            plan = schedule_day(
                schedule,
                day,
                list(schedule.schedulepause_set.all()),
                None if track.calendar_driven else track.units(),
                calendar,
            )
            if plan.kind != DayKind.LEARN:
                continue
            by_id = lessons_by_id(
                step.recording_ids[0] for step in plan.steps if step.recording_ids
            )
            for step in plan.steps:
                lesson = (
                    by_id.get(step.recording_ids[0]) if step.recording_ids else None
                )
                if lesson is None:
                    continue
                label = f"{lesson.section_title or lesson.section} {lesson.unit}"
                labels.append(label)
                key = (lesson.section, lesson.unit)
                if key in seen:
                    continue
                seen.add(key)
                summaries = (
                    tuple(
                        (
                            summary.direction,
                            tuple(
                                (
                                    print_safe
                                    if summary.direction == "rtl"
                                    else print_safe_english
                                )(paragraph)
                                for paragraph in summary.paragraphs
                            ),
                            summary.credit_line,
                        )
                        for summary in summaries_for_perek(lesson.section, lesson.unit)
                    )
                    if lesson.division in NACH_CORPORA
                    else ()
                )
                packet.perakim.append(
                    PacketPerek(
                        label=label,
                        hebrew=perek_name(lesson.section, lesson.unit)
                        if lesson.division in NACH_CORPORA
                        else "",
                        summaries=summaries,
                    )
                )
        if labels:
            packet.days.append(
                PacketDay(
                    label=f"{day:%A}",
                    hebrew_date=hebrew_date(day),
                    text=" · ".join(dict.fromkeys(labels)),
                )
            )
    return packet


def friday_email(
    learner: LearnerSettings, sunday: datetime.date
) -> EmailMultiAlternatives | None:
    """The packet email for the week starting `sunday`, or None if the learner's
    schedules have nothing in it."""
    packet = week_packet(learner, sunday)
    if not packet.perakim:
        return None
    user = learner.user
    site = settings.REMINDER_SITE_URL
    unsubscribe = f"{unsubscribe_url(learner)}?list=friday"
    friday = sunday + datetime.timedelta(days=5)
    count = len(packet.perakim)
    context = {
        "name": user.first_name or user.get_username(),
        "packet": packet,
        "from": f"{sunday:%B} {sunday.day}",
        "to": f"{friday:%B} {friday.day}",
        "count": count,
        "perek_word": "perek" if count == 1 else "perakim",
        "print_url": f"{site}/accounts/print/week/?week={sunday.isoformat()}",
        "settings_url": f"{site}/accounts/reminders/",
        "unsubscribe_url": unsubscribe,
    }
    message = EmailMultiAlternatives(
        subject=f"Your Shabbat packet: {count} {context['perek_word']} to print",
        body=render_to_string("reminders/friday.txt", context),
        from_email=settings.REMINDER_FROM_EMAIL,
        to=[user.email],
        headers={
            "List-Unsubscribe": f"<{unsubscribe}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    message.attach_alternative(
        render_to_string("reminders/friday.html", context), "text/html"
    )
    return message


def _claim(learner: LearnerSettings, day: datetime.date) -> bool:
    previous = learner.last_friday_packet_on
    rows = LearnerSettings.objects.filter(pk=learner.pk)
    rows = (
        rows.filter(last_friday_packet_on=previous)
        if previous is not None
        else rows.filter(last_friday_packet_on__isnull=True)
    )
    return rows.update(last_friday_packet_on=day) == 1


def _release(learner: LearnerSettings, previous: datetime.date | None) -> None:
    LearnerSettings.objects.filter(pk=learner.pk).update(last_friday_packet_on=previous)


def send_due_friday_packets(
    now: datetime.datetime,
    sender: EmailSender | None = None,
    dry_run: bool = False,
) -> RunReport:
    report = RunReport()
    if not enabled():
        report.skip("the Friday packet is off")
        return report
    sender = sender or default_sender()
    learners = LearnerSettings.objects.filter(
        friday_packet_enabled=True, user__is_active=True
    ).select_related("user")
    for learner in learners:
        local = local_now(learner, now)
        day = local.date()
        week_start = sunday_of(day)
        if (
            learner.last_friday_packet_on is not None
            and learner.last_friday_packet_on >= week_start
        ):
            report.skip("already sent this week")
            continue
        if day != send_day(day) or not in_window(local):
            report.skip("not their day")
            continue
        if is_rest_day(day):  # belt and braces: nothing goes out on a rest day
            report.skip("rest day")
            continue
        if not can_email(learner.user):
            report.skip("no verified email")
            continue
        message = friday_email(learner, week_start)
        if message is None:
            report.skip("nothing this week")
            continue
        if dry_run:
            report.sent.append(learner.user.email)
            continue
        previous = learner.last_friday_packet_on
        if not _claim(learner, day):
            report.skip("already sent this week")
            continue
        try:
            sender.send(message)
        except Exception:
            logger.exception("Friday packet to user %s failed", learner.user.pk)
            _release(learner, previous)
            report.failed.append(learner.user.email)
            continue
        OutboundMessage.objects.create(
            user=learner.user,
            channel=Channel.EMAIL,
            kind=OutboundMessage.Kind.WEEKLY,
            day=day,
            provider_id=PROVIDER_ID,
            status=OutboundMessage.Status.SENT,
        )
        report.sent.append(learner.user.email)
    return report
