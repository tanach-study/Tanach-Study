"""Spec 73 (the Release 12 tables) and spec 75's SMS: the daily text, linking a
number, and replies. Nothing reaches the network: a fake sender records texts."""

import datetime
import io
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.library.api import Book
from tssite.progress.api import (
    LearnerSettings,
    PendingAudioDeletion,
    ReadingAttempt,
    UnitCompletion,
)
from tssite.reminders.api import (
    Channel,
    FakeSmsSender,
    InboundMessage,
    OutboundMessage,
    answer_waiting,
    send_due_texts,
    twilio_signature,
)
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
NUMBER = "+14155550123"
TOKEN = "twilio-token"
URL = "https://www.example.com/hooks/sms/"


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


TUESDAY = utc(2026, 12, 8, 12, 35)  # 7:35 AM in New York
SHABBAT = utc(2026, 12, 12, 15, 0)
SUNDAY = utc(2026, 12, 13, 15, 0)
ON = override_settings(
    SMS_ENABLED=True,
    TWILIO_ACCOUNT_SID="AC1",
    TWILIO_AUTH_TOKEN=TOKEN,
    SMS_WEBHOOK_URL=URL,
    REMINDER_SITE_URL="https://www.example.com",
    **GOOGLE_ON,
    **CDN_STORAGE,
)


def learner_on_sms(username: str = "dina", number: str = NUMBER) -> User:
    user = make_learner(username)
    LearnerSettings.objects.create(
        user=user,
        timezone="America/New_York",
        sms_number=number,
        sms_opt_in_at=utc(2026, 12, 1, 12, 0),
        sms_enabled=True,
        sms_time=datetime.time(7, 30),
    )
    Schedule.objects.create(
        owner=user,
        name="All of Nach",
        track="nach",
        start_date=D(2026, 12, 6),
        timezone="America/New_York",
    )
    return user


class FoundationTests(TestCase):
    def test_deleting_an_account_queues_its_recordings_for_deletion(self) -> None:
        user = make_learner()
        book = make_recording().part.unit.book
        assert isinstance(book, Book)
        ReadingAttempt.objects.create(
            user=user,
            book=book,
            chapter=1,
            verse_start=1,
            verse_end=3,
            audio_key="practice/1/a.webm",
        )
        ReadingAttempt.objects.create(
            user=user, book=book, chapter=1, verse_start=4, verse_end=4
        )
        user.delete()
        self.assertFalse(ReadingAttempt.objects.exists())
        self.assertEqual(
            list(PendingAudioDeletion.objects.values_list("key", flat=True)),
            ["practice/1/a.webm"],
        )


@ON
class DailySmsTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.user = learner_on_sms()
        self.sender = FakeSmsSender()

    def test_one_text_a_day_at_their_time(self) -> None:
        early = send_due_texts(
            Channel.SMS, utc(2026, 12, 8, 12, 25), self.sender.send_text
        )
        self.assertEqual(early.sent, [])
        report = send_due_texts(Channel.SMS, TUESDAY, self.sender.send_text)
        self.assertEqual(report.sent, [NUMBER])
        to, text = self.sender.texts[0]
        self.assertEqual(to, NUMBER)
        self.assertIn("Yehoshua 3", text)
        self.assertIn("STOP", text)
        again = send_due_texts(
            Channel.SMS, TUESDAY + datetime.timedelta(minutes=15), self.sender.send_text
        )
        self.assertEqual(again.skipped, {"already sent today": 1})
        row = OutboundMessage.objects.get()
        self.assertEqual((row.channel, row.status), ("sms", "sent"))

    def test_never_on_shabbat(self) -> None:
        report = send_due_texts(
            Channel.SMS, utc(2026, 12, 12, 12, 35), self.sender.send_text
        )
        self.assertEqual(report.sent, [])
        self.assertEqual(self.sender.texts, [])

    def test_the_cost_cap(self) -> None:
        learner_on_sms("avi", "+14155550124")
        with override_settings(SMS_DAILY_CAP=1):
            report = send_due_texts(Channel.SMS, TUESDAY, self.sender.send_text)
        self.assertEqual(len(report.sent), 1)
        self.assertEqual(report.skipped, {"daily cap reached": 1})

    def test_a_failure_is_released_for_the_next_run(self) -> None:
        self.sender.fail = True
        with self.assertLogs("tssite.reminders.channels", "ERROR"):
            report = send_due_texts(Channel.SMS, TUESDAY, self.sender.send_text)
        self.assertEqual(report.failed, [NUMBER])
        self.assertIsNone(LearnerSettings.objects.get().last_sms_on)

    def test_dry_run_and_off(self) -> None:
        out = io.StringIO()
        call_command(
            "send_daily_messages",
            "--channel",
            "sms",
            "--dry-run",
            "--now",
            TUESDAY.isoformat(),
            stdout=out,
        )
        self.assertIn("would send 1", out.getvalue())
        with override_settings(SMS_ENABLED=False), self.assertRaises(CommandError):
            call_command("send_daily_messages", "--channel", "sms", stdout=out)


@ON
class SmsWebhookTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.user = learner_on_sms()
        self.sender = FakeSmsSender()
        patcher = mock.patch("web.views.webhooks._sms_send", self.sender.send_text)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, body: str, sign: bool = True, number: str = NUMBER) -> int:
        params = {"From": number, "Body": body, "MessageSid": "SM1"}
        headers = (
            {"X-Twilio-Signature": twilio_signature(URL, params, TOKEN)} if sign else {}
        )
        return self.client.post("/hooks/sms/", params, headers=headers).status_code

    def test_unsigned_is_refused(self) -> None:
        self.assertEqual(self.post("done", sign=False), 403)
        self.assertFalse(InboundMessage.objects.exists())

    def test_done_marks_today_learned(self) -> None:
        with mock.patch("web.views.webhooks._now", return_value=TUESDAY):
            self.assertEqual(self.post("DONE"), 200)
        self.assertEqual(UnitCompletion.objects.filter(user=self.user).count(), 1)
        self.assertIn("Marked: Yehoshua 3", self.sender.texts[0][1])

    def test_stop_and_help(self) -> None:
        with mock.patch("web.views.webhooks._now", return_value=TUESDAY):
            self.post("HELP")
            self.post("STOP")
        self.assertIn("Msg&data rates may apply", self.sender.texts[0][1])
        self.assertIn("won't get more text messages", self.sender.texts[1][1])
        self.assertFalse(LearnerSettings.objects.get().sms_enabled)

    def test_shabbat_replies_wait_but_stop_is_at_once(self) -> None:
        with mock.patch("web.views.webhooks._now", return_value=SHABBAT):
            self.post("stop")
        self.assertFalse(LearnerSettings.objects.get().sms_enabled)
        self.assertEqual(self.sender.texts, [])
        self.assertEqual(answer_waiting(Channel.SMS, SUNDAY, self.sender.send_text), 1)
        self.assertEqual(len(self.sender.texts), 1)

    def test_a_stranger_leaves_only_a_hash(self) -> None:
        self.post("hello there", number="+14155550999")
        row = InboundMessage.objects.get()
        self.assertEqual((row.user, row.body), (None, ""))
        self.assertTrue(row.from_number_hash)

    @override_settings(SMS_ENABLED=False)
    def test_off_is_a_404(self) -> None:
        self.assertEqual(self.post("done"), 404)


@ON
class LinkingTests(TestCase):
    def setUp(self) -> None:
        self.user = make_learner()
        self.sender = FakeSmsSender()
        patcher = mock.patch("web.views.sms._sender", return_value=self.sender)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client.force_login(self.user)

    def test_code_then_verify(self) -> None:
        page = self.client.get("/accounts/reminders/")
        self.assertContains(page, "Text messages")
        response = self.client.post(
            "/accounts/reminders/sms/", {"number": "+1 415 555 0123"}
        )
        self.assertEqual(response["Location"], "/accounts/reminders/?sms=sent#sms")
        code = self.sender.texts[0][1].split("code is ")[1][:6]
        self.client.post(
            "/accounts/reminders/sms/verify/",
            {"code": "000000" if code != "000000" else "111111"},
        )
        self.assertFalse(LearnerSettings.objects.get().sms_enabled)
        self.client.post("/accounts/reminders/sms/verify/", {"code": code})
        learner = LearnerSettings.objects.get()
        self.assertEqual((learner.sms_number, learner.sms_enabled), (NUMBER, True))
        self.client.post("/accounts/reminders/sms/settings/", {"action": "remove"})
        self.assertEqual(LearnerSettings.objects.get().sms_number, "")

    @override_settings(SMS_ENABLED=False)
    def test_off_by_default(self) -> None:
        self.assertNotContains(self.client.get("/accounts/reminders/"), "Text messages")
        response = self.client.post("/accounts/reminders/sms/", {"number": NUMBER})
        self.assertEqual(response.status_code, 404)
