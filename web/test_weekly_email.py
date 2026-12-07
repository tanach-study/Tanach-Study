"""Spec 25: 'Your week in Tanach', the weekly progress email."""

import datetime
import io
import uuid
from unittest import mock

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.progress.api import (
    LearnerSettings,
    LearningDay,
    is_rest_day,
    mark_learned,
    sunday_of,
    week_totals,
)
from tssite.reminders.api import OutboundMessage, listened, send_day, send_due_weekly
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
SITE = "https://www.example.com"


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


# Sunday December 13, 2026, 8:05 AM in New York
SUNDAY_8AM_NY = utc(2026, 12, 13, 13, 5)


class FailingSender:
    def send(self, message: EmailMultiAlternatives) -> None:
        raise RuntimeError("SES is down")


def sent_message() -> EmailMultiAlternatives:
    message = mail.outbox[-1]
    assert isinstance(message, EmailMultiAlternatives)
    return message


@override_settings(
    REMINDER_SITE_URL=SITE,
    REMINDER_FROM_EMAIL="Tanach Study <reminders@example.com>",
    REMINDER_SENDER="django",
    **GOOGLE_ON,
    **CDN_STORAGE,
)
class WeeklyEmailTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [make_recording(unit=str(n)) for n in range(1, 21)]
        self.user = self.learner("dina")

    def learner(
        self, username: str, zone: str = "America/New_York", verified: bool = True
    ) -> User:
        user = make_learner(username)
        EmailAddress.objects.create(
            user=user, email=user.email, verified=verified, primary=True
        )
        LearnerSettings.objects.create(
            user=user, timezone=zone, weekly_email_enabled=True
        )
        Schedule.objects.create(
            owner=user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone=zone,
        )
        return user

    def learn(self, n: int, day: datetime.date, user: User | None = None) -> None:
        moment = datetime.datetime.combine(day, datetime.time(15), tzinfo=datetime.UTC)
        mark_learned(user or self.user, self.recordings[n - 1].pk, day, moment)

    def listen(self, seconds: int, day: datetime.date) -> None:
        LearningDay.objects.update_or_create(
            user=self.user, day=day, defaults={"listened_seconds": seconds}
        )

    def busy_week(self) -> None:
        """Sunday December 6 to Friday December 11: 4 perakim, 3 h 10 m."""
        for n, day in ((1, 6), (2, 7), (3, 9), (4, 11)):
            self.learn(n, D(2026, 12, day))
        for day in (6, 7, 9, 11):
            self.listen(2850, D(2026, 12, day))  # 47.5 minutes a time: 190 min

    def test_the_email(self) -> None:
        self.busy_week()
        report = send_due_weekly(SUNDAY_8AM_NY)
        self.assertEqual(report.sent, ["dina@example.com"])
        message = sent_message()
        self.assertEqual(message.subject, "Your week in Tanach: 4 perakim, 3 h 10 m")
        self.assertEqual(message.to, ["dina@example.com"])
        self.assertEqual(message.from_email, "Tanach Study <reminders@example.com>")
        self.assertIn("This week: 4 perakim, 3 h 10 m of listening.", message.body)
        self.assertIn("Streak: 1 day. Shabbat", message.body)
        # Sunday to Shabbat, with the days learned marked
        self.assertIn("א [x]  ב [x]  ג [ ]  ד [x]  ה [ ]  ו [x]  ש [-]", message.body)
        # the next lesson is today's, from the schedule: perek 7: Sunday is the seventh learning day
        self.assertIn("Next: Yehoshua 7 (יהושע ז׳)", message.body)
        self.assertIn(f"{SITE}/accounts/today/?source=weekly", message.body)
        html, kind = message.alternatives[0]
        self.assertEqual(kind, "text/html")
        self.assertIn("4 perakim", str(html))
        self.assertIn('lang="he" dir="rtl"', str(html))
        self.assertIn("יהושע ז׳", str(html))

    def test_the_totals_are_the_ones_my_learning_shows(self) -> None:
        self.busy_week()
        totals = week_totals(self.user, D(2026, 12, 6))
        self.assertEqual((totals.perakim, totals.minutes), (4, 190))
        send_due_weekly(SUNDAY_8AM_NY)
        subject = sent_message().subject
        self.assertIn(f"{totals.perakim} perakim", subject)
        self.assertIn(listened(totals.listened_seconds), subject)
        self.client.force_login(self.user)
        with mock.patch("web.views.me._now", return_value=utc(2026, 12, 10, 17, 0)):
            page = self.client.get("/accounts/me/")
        self.assertContains(page, "<strong>4</strong> perakim")
        self.assertContains(page, "<strong>190</strong> min listened")

    def test_one_email_per_week_and_reruns_do_nothing(self) -> None:
        self.busy_week()
        send_due_weekly(SUNDAY_8AM_NY)
        for minutes in (15, 30):
            again = send_due_weekly(SUNDAY_8AM_NY + datetime.timedelta(minutes=minutes))
            self.assertEqual(again.sent, [])
            self.assertEqual(again.skipped, {"already sent this week": 1})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            LearnerSettings.objects.get(user=self.user).last_weekly_email_on,
            D(2026, 12, 13),
        )
        self.assertEqual(OutboundMessage.objects.filter(kind="weekly").count(), 1)
        # a week later there is another, about that week
        self.learn(5, D(2026, 12, 14))
        send_due_weekly(SUNDAY_8AM_NY + datetime.timedelta(days=7))
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("1 perek,", sent_message().subject + ",")
        self.assertNotIn("1 perakim", sent_message().subject)

    def test_the_window(self) -> None:
        self.busy_week()
        self.assertEqual(send_due_weekly(utc(2026, 12, 13, 12, 55)).sent, [])  # 7:55
        self.assertEqual(len(send_due_weekly(utc(2026, 12, 13, 13, 0)).sent), 1)  # 8:00
        self.user2 = self.learner("eli")
        self.learn(1, D(2026, 12, 7), self.user2)
        # eleven AM is outside the window: a scheduler that was down sends nothing late
        late = send_due_weekly(utc(2026, 12, 13, 16, 30))
        self.assertEqual(late.sent, [])
        self.assertEqual(
            late.skipped, {"not their day": 1, "already sent this week": 1}
        )

    def test_other_days_get_nothing(self) -> None:
        self.busy_week()
        for day in (14, 15, 16, 12):
            moment = utc(2026, 12, day, 13, 5)
            self.assertEqual(send_due_weekly(moment).sent, [], day)
        self.assertEqual(mail.outbox, [])

    def test_a_week_with_nothing_sends_nothing(self) -> None:
        # learned two weeks ago, not last week
        self.learn(1, D(2026, 11, 30))
        report = send_due_weekly(SUNDAY_8AM_NY)
        self.assertEqual(report.skipped, {"nothing this week": 1})
        self.assertEqual(mail.outbox, [])

    def test_four_quiet_weeks_get_one_we_saved_your_place_and_then_nothing(
        self,
    ) -> None:
        self.learn(1, D(2026, 11, 8))  # a Sunday, five weeks before Dec 13
        send_due_weekly(SUNDAY_8AM_NY)
        self.assertEqual(len(mail.outbox), 1)
        message = sent_message()
        self.assertEqual(message.subject, "We saved your place in Tanach")
        self.assertIn("We saved your place", message.body)
        self.assertNotIn("Streak", message.body)
        self.assertEqual(
            OutboundMessage.objects.get(kind="weekly").provider_id, "saved-place"
        )
        for weeks in range(1, 8):
            send_due_weekly(SUNDAY_8AM_NY + datetime.timedelta(weeks=weeks))
        self.assertEqual(len(mail.outbox), 1)
        # they come back, then drift away again: one more note, no more
        self.learn(2, D(2027, 1, 20))
        send_due_weekly(
            SUNDAY_8AM_NY + datetime.timedelta(weeks=6)
        )  # Jan 31: has a week
        self.assertEqual(len(mail.outbox), 2)
        for weeks in range(8, 20):
            send_due_weekly(SUNDAY_8AM_NY + datetime.timedelta(weeks=weeks))
        subjects = [m.subject for m in mail.outbox]
        self.assertEqual(subjects.count("We saved your place in Tanach"), 2)
        self.assertEqual(len(mail.outbox), 3)

    def test_three_quiet_weeks_are_not_four(self) -> None:
        self.learn(
            1, D(2026, 11, 15)
        )  # Sunday, four weeks back from Dec 13: last week is the 4th
        report = send_due_weekly(SUNDAY_8AM_NY)
        self.assertEqual(report.sent, [])
        self.assertEqual(report.skipped, {"nothing this week": 1})

    def test_someone_who_never_learned_gets_nothing(self) -> None:
        report = send_due_weekly(SUNDAY_8AM_NY)
        self.assertEqual(report.sent, [])
        self.assertEqual(mail.outbox, [])

    def test_never_on_a_chag_it_goes_to_the_next_weekday(self) -> None:
        # Sukkot's second day (outside Israel) is Sunday, September 27, 2026
        self.assertTrue(is_rest_day(D(2026, 9, 27)))
        self.assertFalse(is_rest_day(D(2026, 9, 28)))
        self.assertEqual(send_day(D(2026, 9, 27)), D(2026, 9, 28))
        self.assertEqual(send_day(D(2026, 9, 30)), D(2026, 9, 28))
        self.assertEqual(send_day(D(2026, 12, 13)), D(2026, 12, 13))
        self.learn(1, D(2026, 9, 22))
        sunday = utc(2026, 9, 27, 12, 5)
        self.assertEqual(send_due_weekly(sunday).sent, [])
        monday = send_due_weekly(utc(2026, 9, 28, 12, 5))
        self.assertEqual(monday.sent, ["dina@example.com"])
        self.assertEqual(
            LearnerSettings.objects.get().last_weekly_email_on, D(2026, 9, 28)
        )
        # and not again on Tuesday
        self.assertEqual(send_due_weekly(utc(2026, 9, 29, 12, 5)).sent, [])

    def test_no_weekday_that_is_a_rest_day_is_ever_chosen(self) -> None:
        day = D(2026, 1, 4)
        while day < D(2028, 1, 1):
            chosen = send_day(day)
            self.assertFalse(is_rest_day(chosen), chosen)
            self.assertEqual(sunday_of(chosen), day)
            day += datetime.timedelta(days=7)

    def test_the_week_is_local_sunday_to_saturday(self) -> None:
        sydney = self.learner("noa", zone="Australia/Sydney")
        self.learn(1, D(2026, 12, 12), sydney)  # their Saturday: counts in the week
        self.learn(2, D(2026, 12, 13), sydney)  # their Sunday: next week
        # Sunday 8:05 AM in Sydney is still Saturday evening in UTC
        moment = utc(2026, 12, 12, 21, 5)
        self.assertEqual(moment.astimezone(datetime.UTC).weekday(), 5)
        report = send_due_weekly(moment)
        self.assertEqual(report.sent, ["noa@example.com"])
        self.assertTrue(
            sent_message().subject.startswith("Your week in Tanach: 1 perek")
        )
        self.assertEqual(OutboundMessage.objects.get().day, D(2026, 12, 13))

    def test_who_does_not_get_one(self) -> None:
        self.busy_week()
        LearnerSettings.objects.filter(user=self.user).update(
            weekly_email_enabled=False
        )
        self.assertEqual(send_due_weekly(SUNDAY_8AM_NY).sent, [])
        LearnerSettings.objects.update(weekly_email_enabled=True)
        EmailAddress.objects.update(verified=False)
        report = send_due_weekly(SUNDAY_8AM_NY)
        self.assertEqual(report.skipped, {"no verified email": 1})
        EmailAddress.objects.update(verified=True)
        User.objects.update(is_active=False)
        self.assertEqual(send_due_weekly(SUNDAY_8AM_NY).sent, [])
        self.assertEqual(mail.outbox, [])

    def test_a_failed_send_is_tried_again(self) -> None:
        self.busy_week()
        report = send_due_weekly(SUNDAY_8AM_NY, sender=FailingSender())
        self.assertEqual(report.failed, ["dina@example.com"])
        self.assertIsNone(LearnerSettings.objects.get().last_weekly_email_on)
        self.assertFalse(OutboundMessage.objects.exists())
        retry = send_due_weekly(SUNDAY_8AM_NY + datetime.timedelta(minutes=15))
        self.assertEqual(len(retry.sent), 1)

    def test_dry_run_sends_and_marks_nothing(self) -> None:
        self.busy_week()
        report = send_due_weekly(SUNDAY_8AM_NY, dry_run=True)
        self.assertEqual(report.sent, ["dina@example.com"])
        self.assertEqual(mail.outbox, [])
        self.assertIsNone(LearnerSettings.objects.get().last_weekly_email_on)

    def test_it_is_kind_and_never_compares(self) -> None:
        self.busy_week()
        send_due_weekly(SUNDAY_8AM_NY)
        body = sent_message().body.lower()
        for word in (
            "behind",
            "missed",
            "other learners",
            "ranking",
            "better than",
            "%",
        ):
            self.assertNotIn(word, body)

    def test_the_unsubscribe_link_stops_only_the_weekly_email(self) -> None:
        self.busy_week()
        LearnerSettings.objects.update(reminder_enabled=True)
        send_due_weekly(SUNDAY_8AM_NY)
        message = sent_message()
        token = LearnerSettings.objects.get().unsubscribe_token
        link = f"{SITE}/accounts/reminders/unsubscribe/{token}/?list=weekly"
        self.assertEqual(message.extra_headers["List-Unsubscribe"], f"<{link}>")
        self.assertEqual(
            message.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click"
        )
        self.assertIn(link, message.body)
        path = f"/accounts/reminders/unsubscribe/{token}/?list=weekly"
        asked = self.client.get(path)
        self.assertContains(asked, "Stop the weekly email?")
        self.assertTrue(
            LearnerSettings.objects.get().weekly_email_enabled
        )  # GET only asks
        done = self.client.post(path)
        self.assertContains(done, "No more weekly emails")
        row = LearnerSettings.objects.get()
        self.assertFalse(row.weekly_email_enabled)
        self.assertTrue(row.reminder_enabled)
        self.assertEqual(self.client.get(path).status_code, 200)
        # the daily link still stops the daily email only
        self.client.post(f"/accounts/reminders/unsubscribe/{token}/")
        self.assertFalse(LearnerSettings.objects.get().reminder_enabled)
        unknown = self.client.get(
            f"/accounts/reminders/unsubscribe/{uuid.uuid4()}/?list=weekly"
        )
        self.assertEqual(unknown.status_code, 404)

    def test_the_toggle_on_the_reminders_page(self) -> None:
        LearnerSettings.objects.update(weekly_email_enabled=False)
        self.client.force_login(self.user)
        page = self.client.get("/accounts/reminders/")
        self.assertContains(page, "Your week in Tanach")
        self.assertNotRegex(page.content.decode(), r'name="weekly"[^>]* checked')
        response = self.client.post(
            "/accounts/reminders/", {"weekly": "on", "time": "07:00", "timezone": ""}
        )
        self.assertEqual(response.status_code, 302)
        row = LearnerSettings.objects.get()
        self.assertTrue(row.weekly_email_enabled)
        self.assertFalse(row.reminder_enabled)  # the daily switch was not touched on
        page = self.client.get("/accounts/reminders/")
        self.assertRegex(page.content.decode(), r'name="weekly"[^>]* checked')
        self.client.post("/accounts/reminders/", {"time": "07:00", "timezone": ""})
        self.assertFalse(LearnerSettings.objects.get().weekly_email_enabled)

    def test_the_command(self) -> None:
        self.busy_week()
        out = io.StringIO()
        call_command(
            "send_weekly_email",
            "--dry-run",
            "--now",
            "2026-12-13T13:05:00Z",
            stdout=out,
        )
        self.assertIn("would send 1", out.getvalue())
        self.assertEqual(mail.outbox, [])
        out = io.StringIO()
        call_command("send_weekly_email", "--now", "2026-12-13T13:05:00Z", stdout=out)
        self.assertIn("sent 1, failed 0", out.getvalue())
        self.assertEqual(len(mail.outbox), 1)
        out = io.StringIO()
        call_command("send_weekly_email", "--now", "2026-12-13T13:20:00Z", stdout=out)
        self.assertIn("skipped 1: already sent this week", out.getvalue())
        with self.assertRaisesRegex(CommandError, "time zone"):
            call_command("send_weekly_email", "--now", "2026-12-13T13:05:00")

    def test_listened(self) -> None:
        self.assertEqual(listened(59), "")
        self.assertEqual(listened(60), "1 m")
        self.assertEqual(listened(45 * 60), "45 m")
        self.assertEqual(listened(3600), "1 h")
        self.assertEqual(listened(11400), "3 h 10 m")
