"""Slice 07: the daily email reminder (sent with the locmem email backend)."""

import datetime
import io
from unittest import mock

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.progress.api import LearnerSettings, mark_learned
from tssite.reminders.api import (
    SesSender,
    can_email,
    send_due_reminders,
    send_time,
)
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


# Tuesday December 8, 2026, 7:05 AM in New York
TUESDAY_7AM_NY = utc(2026, 12, 8, 12, 5)


class FailingSender:
    def send(self, message: EmailMultiAlternatives) -> None:
        raise RuntimeError("SES is down")


@override_settings(
    REMINDER_SITE_URL="https://www.example.com",
    REMINDER_FROM_EMAIL="Tanach Study <reminders@example.com>",
    REMINDER_SENDER="django",
    **CDN_STORAGE,
)
class SendTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [make_recording(unit=str(n)) for n in range(1, 11)]
        self.user = self.learner_with_email("dina")

    def learner_with_email(self, username: str, verified: bool = True) -> User:
        user = make_learner(username)
        EmailAddress.objects.create(
            user=user, email=user.email, verified=verified, primary=True
        )
        LearnerSettings.objects.create(
            user=user,
            timezone="America/New_York",
            reminder_enabled=True,
            reminder_time=datetime.time(7, 0),
        )
        Schedule.objects.create(
            owner=user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )
        return user

    def test_the_email(self) -> None:
        report = send_due_reminders(TUESDAY_7AM_NY)
        self.assertEqual(report.sent, ["dina@example.com"])
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        assert isinstance(message, EmailMultiAlternatives)
        self.assertEqual(message.subject, "Today: Yehoshua 3 · יהושע ג׳")
        self.assertEqual(message.to, ["dina@example.com"])
        self.assertEqual(message.from_email, "Tanach Study <reminders@example.com>")
        token = LearnerSettings.objects.get(user=self.user).unsubscribe_token
        unsubscribe = f"https://www.example.com/accounts/reminders/unsubscribe/{token}/"
        self.assertEqual(message.extra_headers["List-Unsubscribe"], f"<{unsubscribe}>")
        self.assertEqual(
            message.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click"
        )
        self.assertIn(
            "https://www.example.com/accounts/today/?source=email", message.body
        )
        self.assertIn("Perek 3 of 10", message.body)
        html, kind = message.alternatives[0]
        self.assertEqual(kind, "text/html")
        self.assertIn("Listen now", str(html))
        self.assertIn(unsubscribe, str(html))

    def test_once_a_day(self) -> None:
        send_due_reminders(TUESDAY_7AM_NY)
        later = send_due_reminders(TUESDAY_7AM_NY + datetime.timedelta(minutes=15))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(later.skipped, {"already sent today": 1})
        self.assertEqual(
            LearnerSettings.objects.get(user=self.user).last_reminder_on, D(2026, 12, 8)
        )
        send_due_reminders(TUESDAY_7AM_NY + datetime.timedelta(days=1))
        self.assertEqual(len(mail.outbox), 2)

    def test_at_their_time_in_their_zone(self) -> None:
        # 6:55 AM in New York: not yet; 7:00 AM is 12:00 UTC
        self.assertEqual(send_due_reminders(utc(2026, 12, 8, 11, 55)).sent, [])
        self.assertEqual(len(send_due_reminders(utc(2026, 12, 8, 12, 0)).sent), 1)

    def test_not_hours_late(self) -> None:
        # 10:05 AM in New York is past the three-hour window
        report = send_due_reminders(utc(2026, 12, 8, 15, 5))
        self.assertEqual(report.skipped, {"not their time": 1})

    def test_a_learner_in_jerusalem(self) -> None:
        LearnerSettings.objects.filter(user=self.user).update(timezone="Asia/Jerusalem")
        # 7:05 AM Tuesday in Jerusalem is 05:05 UTC
        self.assertEqual(len(send_due_reminders(utc(2026, 12, 8, 5, 5)).sent), 1)

    def test_none_on_shabbat_or_yom_tov(self) -> None:
        shabbat = send_due_reminders(utc(2026, 12, 12, 12, 5))
        self.assertEqual(shabbat.skipped, {"no class today (rest)": 1})
        Schedule.objects.update(start_date=D(2027, 4, 19))
        pesach = send_due_reminders(utc(2027, 4, 22, 11, 5))  # 7:05 AM EDT
        self.assertEqual(pesach.skipped, {"no class today (rest)": 1})
        self.assertEqual(mail.outbox, [])

    def test_by_noon_before_shabbat(self) -> None:
        settings = LearnerSettings.objects.get(user=self.user)
        settings.reminder_time = datetime.time(20, 0)
        settings.save()
        self.assertEqual(send_time(settings, D(2026, 12, 11)), datetime.time(12, 0))
        self.assertEqual(send_time(settings, D(2026, 12, 10)), datetime.time(20, 0))
        # Friday 12:05 PM in New York
        self.assertEqual(len(send_due_reminders(utc(2026, 12, 11, 17, 5)).sent), 1)

    def test_who_does_not_get_one(self) -> None:
        unverified = self.learner_with_email("leah", verified=False)
        off = self.learner_with_email("rivka")
        LearnerSettings.objects.filter(user=off).update(reminder_enabled=False)
        no_schedule = self.learner_with_email("sara")
        Schedule.objects.filter(owner=no_schedule).delete()
        inactive = self.learner_with_email("miriam")
        User.objects.filter(pk=inactive.pk).update(is_active=False)
        report = send_due_reminders(TUESDAY_7AM_NY)
        self.assertEqual(report.sent, ["dina@example.com"])
        self.assertEqual(report.skipped, {"no verified email": 1, "no schedule": 1})
        self.assertFalse(can_email(unverified))

    @override_settings(REMINDERS_REQUIRE_VERIFIED_EMAIL=False)
    def test_the_verified_email_rule_can_be_turned_off(self) -> None:
        self.learner_with_email("leah", verified=False)
        self.assertEqual(len(send_due_reminders(TUESDAY_7AM_NY).sent), 2)

    def test_a_failed_send_is_tried_again_next_run(self) -> None:
        report = send_due_reminders(TUESDAY_7AM_NY, sender=FailingSender())
        self.assertEqual(report.failed, ["dina@example.com"])
        self.assertIsNone(LearnerSettings.objects.get(user=self.user).last_reminder_on)
        retry = send_due_reminders(TUESDAY_7AM_NY + datetime.timedelta(minutes=15))
        self.assertEqual(retry.sent, ["dina@example.com"])

    def test_dry_run_sends_and_marks_nothing(self) -> None:
        report = send_due_reminders(TUESDAY_7AM_NY, dry_run=True)
        self.assertEqual(report.sent, ["dina@example.com"])
        self.assertEqual(mail.outbox, [])
        self.assertIsNone(LearnerSettings.objects.get(user=self.user).last_reminder_on)

    def test_the_streak_is_in_the_email(self) -> None:
        mark_learned(self.user, self.recordings[1].pk, D(2026, 12, 7), TUESDAY_7AM_NY)
        send_due_reminders(TUESDAY_7AM_NY)
        self.assertIn("1-day streak", mail.outbox[0].body)

    def test_the_command(self) -> None:
        with self.assertRaises(CommandError):
            call_command("send_daily_reminders", stdout=io.StringIO())
        out = io.StringIO()
        call_command(
            "send_daily_reminders",
            "--dry-run",
            "--now",
            "2026-12-08T12:05Z",
            stdout=out,
        )
        self.assertIn("would send 1", out.getvalue())
        self.assertEqual(mail.outbox, [])
        with override_settings(REMINDERS_ENABLED=True):
            out = io.StringIO()
            call_command(
                "send_daily_reminders", "--now", "2026-12-08T12:05+00:00", stdout=out
            )
        self.assertIn("sent 1", out.getvalue())
        self.assertEqual(len(mail.outbox), 1)
        with self.assertRaises(CommandError):
            call_command(
                "send_daily_reminders",
                "--dry-run",
                "--now",
                "2026-12-08T12:05",
                stdout=io.StringIO(),
            )


@override_settings(REMINDER_SES_REGION="us-east-1", REMINDER_SES_CONFIGURATION_SET="")
class SesSenderTests(TestCase):
    def test_it_sends_the_raw_message(self) -> None:
        client = mock.MagicMock()
        with mock.patch("tssite.reminders.senders.boto3.client", return_value=client):
            sender = SesSender()
        message = EmailMultiAlternatives(
            "Today",
            "Body",
            "Tanach Study <r@example.com>",
            ["dina@example.com"],
            headers={"List-Unsubscribe": "<https://example.com/u/>"},
        )
        sender.send(message)
        kwargs = client.send_email.call_args.kwargs
        self.assertEqual(kwargs["Destination"], {"ToAddresses": ["dina@example.com"]})
        raw = kwargs["Content"]["Raw"]["Data"]
        self.assertIn(b"List-Unsubscribe: <https://example.com/u/>", raw)
        self.assertNotIn("ConfigurationSetName", kwargs)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class ReminderPagesTests(TestCase):
    def setUp(self) -> None:
        self.user = make_learner()
        self.client.force_login(self.user)

    def test_turning_it_on(self) -> None:
        page = self.client.get("/accounts/reminders/")
        self.assertContains(page, "Today's perek in your inbox")
        self.assertContains(page, '<option value="07:00" selected>7:00 AM</option>')
        response = self.client.post(
            "/accounts/reminders/",
            {"enabled": "on", "time": "06:30", "timezone": "Asia/Jerusalem"},
        )
        self.assertRedirects(response, "/accounts/reminders/?saved=1")
        settings = LearnerSettings.objects.get(user=self.user)
        self.assertEqual(
            (settings.reminder_enabled, settings.reminder_time, settings.timezone),
            (True, datetime.time(6, 30), "Asia/Jerusalem"),
        )

    def test_a_time_off_the_list_is_refused(self) -> None:
        response = self.client.post("/accounts/reminders/", {"time": "03:17"})
        self.assertEqual(response.status_code, 400)

    def test_unsubscribe_asks_then_stops_it(self) -> None:
        settings = LearnerSettings.objects.create(user=self.user, reminder_enabled=True)
        self.client.logout()
        url = f"/accounts/reminders/unsubscribe/{settings.unsubscribe_token}/"
        page = self.client.get(url)
        self.assertContains(page, "Stop the daily email?")
        settings.refresh_from_db()
        self.assertTrue(
            settings.reminder_enabled
        )  # a GET (a mail scanner) does nothing
        self.assertIn("no-store", page["Cache-Control"])

    def test_one_click_unsubscribe_needs_no_csrf_token(self) -> None:
        settings = LearnerSettings.objects.create(user=self.user, reminder_enabled=True)
        client = self.client_class(enforce_csrf_checks=True)
        url = f"/accounts/reminders/unsubscribe/{settings.unsubscribe_token}/"
        response = client.post(url, {"List-Unsubscribe": "One-Click"})
        self.assertContains(response, "You're unsubscribed")
        settings.refresh_from_db()
        self.assertFalse(settings.reminder_enabled)

    def test_an_unknown_link(self) -> None:
        response = self.client.get(
            "/accounts/reminders/unsubscribe/00000000-0000-0000-0000-000000000000/"
        )
        self.assertEqual(response.status_code, 404)

    def test_today_offers_the_email(self) -> None:
        make_recording()
        tomorrow = datetime.date.today() + datetime.timedelta(days=2)
        Schedule.objects.create(owner=self.user, name="Nach", start_date=tomorrow)
        self.assertContains(
            self.client.get("/accounts/today/"), "Get today's perek by email"
        )
        LearnerSettings.objects.update_or_create(
            user=self.user, defaults={"reminder_enabled": True}
        )
        self.assertNotContains(
            self.client.get("/accounts/today/"), "Get today's perek by email"
        )
