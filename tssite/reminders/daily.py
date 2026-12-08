"""Who gets a reminder now, and sending it once a day.

`send_due_reminders(now)` is what `manage.py send_daily_reminders` runs every
15 minutes. A learner is due when:

- they turned reminders on, their account is active and has an email address
  (verified by Google, unless REMINDERS_REQUIRE_VERIFIED_EMAIL is off);
- it is at or after their reminder time in their time zone, and less than
  REMINDER_WINDOW_HOURS after it (on the day before Shabbat or yom tov the
  time is REMINDER_EREV_LATEST_HOUR at the latest);
- they have not had today's reminder (`LearnerSettings.last_reminder_on`);
- their active schedule has perakim for today: no email on Shabbat, yom tov,
  a pause, before the start or after the end.

The day is claimed (`last_reminder_on` set with a conditional update) before
the email goes out, so two runs at once cannot both send it; if sending
fails the claim is undone and the next run tries again.
"""

import datetime
import logging
import zoneinfo
from dataclasses import dataclass, field

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.contrib.auth.models import User

from tssite.content.api import PromptView, post_for, table_questions
from tssite.progress.api import LearnerSettings, is_rest_day, streak_for
from tssite.reminders.compose import reminder_email
from tssite.reminders.senders import EmailSender, default_sender
from tssite.schedules.api import (
    DayKind,
    Schedule,
    paused_days,
    schedule_day,
    track_of,
    valid_timezone,
    week_for,
)

logger = logging.getLogger(__name__)


@dataclass
class RunReport:
    sent: list[str] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    failed: list[str] = field(default_factory=list)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def has_verified_email(user: User) -> bool:
    """Whether Google (via allauth) says the account's email is verified."""
    if not user.email:
        return False
    if EmailAddress.objects.filter(
        user=user, email__iexact=user.email, verified=True
    ).exists():
        return True
    for account in SocialAccount.objects.filter(user=user, provider="google"):
        data = account.extra_data
        if (
            isinstance(data, dict)
            and data.get("email_verified") is True
            and str(data.get("email", "")).lower() == user.email.lower()
        ):
            return True
    return False


def can_email(user: User) -> bool:
    if not user.is_active or not user.email:
        return False
    if settings.REMINDERS_REQUIRE_VERIFIED_EMAIL:
        return has_verified_email(user)
    return True


def local_now(learner: LearnerSettings, now: datetime.datetime) -> datetime.datetime:
    zone = learner.timezone if valid_timezone(learner.timezone) else "UTC"
    return now.astimezone(zoneinfo.ZoneInfo(zone))


def send_time(learner: LearnerSettings, day: datetime.date) -> datetime.time:
    """The learner's reminder time on `day` (earlier before Shabbat or yom tov)."""
    chosen = learner.reminder_time
    latest = datetime.time(settings.REMINDER_EREV_LATEST_HOUR, 0)
    if is_rest_day(day + datetime.timedelta(days=1)) and chosen > latest:
        return latest
    return chosen


def in_window(learner: LearnerSettings, local: datetime.datetime) -> bool:
    start = datetime.datetime.combine(
        local.date(), send_time(learner, local.date()), tzinfo=local.tzinfo
    )
    end = start + datetime.timedelta(hours=settings.REMINDER_WINDOW_HOURS)
    return start <= local < end


def _claim(learner: LearnerSettings, day: datetime.date) -> bool:
    """Mark today's reminder as taken; False if another run took it first."""
    previous = learner.last_reminder_on
    claimed = (
        LearnerSettings.objects.filter(pk=learner.pk, last_reminder_on=previous).update(
            last_reminder_on=day
        )
        if previous is not None
        else LearnerSettings.objects.filter(
            pk=learner.pk, last_reminder_on__isnull=True
        ).update(last_reminder_on=day)
    )
    return claimed == 1


def _release(learner: LearnerSettings, previous: datetime.date | None) -> None:
    LearnerSettings.objects.filter(pk=learner.pk).update(last_reminder_on=previous)


def shabbat_table(
    learner: LearnerSettings, day: datetime.date, unit_ids: list[int]
) -> list[PromptView]:
    """The family questions for the שבת table (spec 64), in the email of the day
    before Shabbat or a yom tov only, so they never arrive on the day itself:
    the coming parasha's, then today's perakim's. Published ones only, and none
    while DISCUSSION_ENABLED is off."""
    if not settings.DISCUSSION_ENABLED or not is_rest_day(
        day + datetime.timedelta(days=1)
    ):
        return []
    week = week_for(day + datetime.timedelta(days=1), learner.calendar)
    slugs = [slug for _sefer, slug in week.parashot] if week else []
    return table_questions(slugs, unit_ids)


def send_due_reminders(
    now: datetime.datetime,
    sender: EmailSender | None = None,
    dry_run: bool = False,
) -> RunReport:
    report = RunReport()
    sender = sender or default_sender()
    learners = LearnerSettings.objects.filter(
        reminder_enabled=True, user__is_active=True
    ).select_related("user")
    for learner in learners:
        local = local_now(learner, now)
        day = local.date()
        if learner.last_reminder_on == day:
            report.skip("already sent today")
            continue
        if not in_window(learner, local):
            report.skip("not their time")
            continue
        if not can_email(learner.user):
            report.skip("no verified email")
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
        pauses = list(schedule.schedulepause_set.all())
        track = track_of(schedule.track)
        plan = schedule_day(schedule, day, pauses)
        if plan.kind != DayKind.LEARN:
            report.skip(f"no class today ({plan.kind.value})")
            continue
        streak = streak_for(learner.user, day, paused_days(pauses))
        message = reminder_email(
            learner,
            track,
            plan,
            streak,
            day,
            post_for(schedule.id, day),
            media_pref=schedule.media_pref,
            table=shabbat_table(learner, day, [s.unit_id for s in plan.steps]),
        )
        if message is None:
            report.skip("nothing to send")
            continue
        if dry_run:
            report.sent.append(learner.user.email)
            continue
        previous = learner.last_reminder_on
        if not _claim(learner, day):
            report.skip("already sent today")
            continue
        try:
            sender.send(message)
        except Exception:
            logger.exception("reminder to user %s failed", learner.user.pk)
            _release(learner, previous)
            report.failed.append(learner.user.email)
            continue
        report.sent.append(learner.user.email)
    return report
