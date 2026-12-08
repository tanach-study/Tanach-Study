"""The weekly Shabbat reader by email (spec 68; J35a).

`send_due_reader(now)` is what `manage.py send_shabbat_reader` runs every 15
minutes. A subscriber is due when:

- SHABBAT_READER_ENABLED is on (decision D-38), they turned the reader on and
  their address can be emailed (the same rule as the daily email);
- it is their local send day at READER_SEND_HOUR (18:00) or up to
  REMINDER_WINDOW_HOURS after: Thursday, or the weekday before when Thursday is
  a yom tov (Shavuot, for example). Never on Shabbat or yom tov;
- staff have approved that Shabbat's reader (every synopsis checked by a
  person), and it has pieces from the writers, topics and languages they chose;
- they have not had this week's (`ReaderSubscription.last_sent_on`).

One email a week: English pieces first, then the Hebrew ones in their own
right-to-left section; Sephardic writers first in each. With DISCUSSION_ENABLED
on (Track D, spec 64; C-15) it ends with the published family questions for the
שבת table on that week's parasha (Integration 02).
"""

import datetime
import logging
import zoneinfo

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from tssite.content.api import Piece, PromptView, approved_pieces, table_questions
from tssite.progress.api import LearnerSettings, is_rest_day
from tssite.reminders.daily import RunReport, can_email
from tssite.reminders.models import ReaderSubscription
from tssite.reminders.senders import EmailSender, default_sender
from tssite.schedules.api import shabbat_of, valid_timezone, week_for

logger = logging.getLogger(__name__)

THURSDAY = 3


def reader_send_day(shabbat: datetime.date) -> datetime.date:
    """Thursday before `shabbat`, or the nearest weekday before it that is not
    a yom tov."""
    day = shabbat - datetime.timedelta(days=2)
    while is_rest_day(day):
        day -= datetime.timedelta(days=1)
    return day


def subscriber_zone(subscription: ReaderSubscription) -> zoneinfo.ZoneInfo:
    learner = LearnerSettings.objects.filter(user_id=subscription.user_id).first()
    zone = learner.timezone if learner is not None else ""
    if not zone or not valid_timezone(zone):
        zone = settings.READER_DEFAULT_TIMEZONE
    return zoneinfo.ZoneInfo(zone)


def in_window(local: datetime.datetime) -> bool:
    start = datetime.datetime.combine(
        local.date(), datetime.time(settings.READER_SEND_HOUR, 0), tzinfo=local.tzinfo
    )
    end = start + datetime.timedelta(hours=settings.REMINDER_WINDOW_HOURS)
    return start <= local < end


def unsubscribe_url(subscription: ReaderSubscription) -> str:
    return (
        f"{settings.REMINDER_SITE_URL}/accounts/reader/unsubscribe/"
        f"{subscription.unsubscribe_token}/"
    )


def languages_for(subscription: ReaderSubscription) -> list[str]:
    if subscription.language == ReaderSubscription.Language.ENGLISH:
        return ["en", "both"]
    if subscription.language == ReaderSubscription.Language.HEBREW:
        return ["he", "both"]
    return ["en", "he", "both"]


def pieces_for(subscription: ReaderSubscription, shabbat: datetime.date) -> list[Piece]:
    return approved_pieces(
        shabbat,
        subscription.sources.values_list("id", flat=True),
        list(subscription.topics or []),
        languages_for(subscription),
    )


def reader_table(
    subscription: ReaderSubscription, shabbat: datetime.date
) -> list[PromptView]:
    """Published שבת-table questions on the week's parasha (spec 64), in the
    subscriber's calendar (Israel or diaspora). None while DISCUSSION_ENABLED
    is off. The reader goes out on Thursday, so they never arrive on שבת."""
    if not settings.DISCUSSION_ENABLED:
        return []
    learner = LearnerSettings.objects.filter(user_id=subscription.user_id).first()
    calendar = learner.calendar if learner is not None else "diaspora"
    week = week_for(shabbat, calendar)
    slugs = [slug for _sefer, slug in week.parashot] if week is not None else []
    return table_questions(slugs) if slugs else []


def reader_email(
    subscription: ReaderSubscription, shabbat: datetime.date, pieces: list[Piece]
) -> EmailMultiAlternatives | None:
    if not pieces:
        return None
    user = subscription.user
    week = week_for(shabbat)
    name_en = week.name_en if week is not None else ""
    name_he = week.name_he if week is not None else ""
    # Mixed subjects: English first
    subject = "Your Shabbat reader"
    if name_en:
        subject += f": {name_en}"
        if name_he:
            subject += f" · {name_he}"
    unsubscribe = unsubscribe_url(subscription)
    site = settings.REMINDER_SITE_URL
    context = {
        "name": user.first_name or user.get_username(),
        "parasha_en": name_en,
        "parasha_he": name_he,
        "shabbat": f"{shabbat:%B} {shabbat.day}",
        "english": [p for p in pieces if p.language != "he"],
        "hebrew": [p for p in pieces if p.language == "he"],
        "table": reader_table(subscription, shabbat),
        "settings_url": f"{site}/accounts/reader/",
        "unsubscribe_url": unsubscribe,
    }
    message = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string("reminders/reader.txt", context),
        from_email=settings.REMINDER_FROM_EMAIL,
        to=[user.email],
        headers={
            "List-Unsubscribe": f"<{unsubscribe}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    message.attach_alternative(
        render_to_string("reminders/reader.html", context), "text/html"
    )
    return message


def _claim(subscription: ReaderSubscription, day: datetime.date) -> bool:
    previous = subscription.last_sent_on
    rows = ReaderSubscription.objects.filter(pk=subscription.pk)
    rows = (
        rows.filter(last_sent_on=previous)
        if previous is not None
        else rows.filter(last_sent_on__isnull=True)
    )
    return rows.update(last_sent_on=day) == 1


def send_due_reader(
    now: datetime.datetime,
    sender: EmailSender | None = None,
    dry_run: bool = False,
) -> RunReport:
    report = RunReport()
    if not settings.SHABBAT_READER_ENABLED:
        report.skip("reader is off")
        return report
    sender = sender or default_sender()
    subscriptions = ReaderSubscription.objects.filter(
        enabled=True, user__is_active=True
    ).select_related("user")
    for subscription in subscriptions:
        local = now.astimezone(subscriber_zone(subscription))
        day = local.date()
        if is_rest_day(day):
            report.skip("Shabbat or yom tov")
            continue
        shabbat = shabbat_of(day)
        if day != reader_send_day(shabbat) or not in_window(local):
            report.skip("not their day")
            continue
        if (
            subscription.last_sent_on is not None
            and subscription.last_sent_on >= shabbat - datetime.timedelta(days=6)
        ):
            report.skip("already sent this week")
            continue
        if not can_email(subscription.user):
            report.skip("no verified email")
            continue
        message = reader_email(subscription, shabbat, pieces_for(subscription, shabbat))
        if message is None:
            report.skip("nothing approved for them this week")
            continue
        if dry_run:
            report.sent.append(subscription.user.email)
            continue
        previous = subscription.last_sent_on
        if not _claim(subscription, day):
            report.skip("already sent this week")
            continue
        try:
            sender.send(message)
        except Exception:
            logger.exception("Shabbat reader to user %s failed", subscription.user_id)
            ReaderSubscription.objects.filter(pk=subscription.pk).update(
                last_sent_on=previous
            )
            report.failed.append(subscription.user.email)
            continue
        report.sent.append(subscription.user.email)
    return report
