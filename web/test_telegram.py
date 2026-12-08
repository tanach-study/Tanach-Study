"""Spec 75's Telegram: linking with a /start token, the daily message, replies,
and the webhook secret. A fake sender records messages; nothing reaches Telegram."""

import datetime
import io
import json
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.progress.api import LearnerSettings, UnitCompletion
from tssite.reminders.api import (
    Channel,
    FakeTelegramSender,
    InboundMessage,
    command_text,
    link_token,
    link_url,
    read_link_token,
    send_due_texts,
)
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
SECRET = "hook-secret"
CHAT = "424242"


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


TUESDAY = utc(2026, 12, 8, 12, 35)
SHABBAT = utc(2026, 12, 12, 15, 0)
ON = override_settings(
    TELEGRAM_ENABLED=True,
    TELEGRAM_BOT_TOKEN="123:abc",
    TELEGRAM_WEBHOOK_SECRET=SECRET,
    TELEGRAM_BOT_NAME="TanachStudyBot",
    REMINDER_SITE_URL="https://www.example.com",
    **GOOGLE_ON,
    **CDN_STORAGE,
)


def learner(username: str = "dina", chat: str = "") -> User:
    user = make_learner(username)
    LearnerSettings.objects.create(
        user=user,
        timezone="America/New_York",
        telegram_chat_id=chat,
        telegram_enabled=bool(chat),
        telegram_time=datetime.time(7, 30),
    )
    Schedule.objects.create(
        owner=user,
        name="All of Nach",
        track="nach",
        start_date=D(2026, 12, 6),
        timezone="America/New_York",
    )
    return user


def update(text: str, chat: str = CHAT, kind: str = "private") -> str:
    return json.dumps(
        {
            "update_id": 1,
            "message": {"chat": {"id": int(chat), "type": kind}, "text": text},
        }
    )


class TokenTests(TestCase):
    def test_tokens(self) -> None:
        token = link_token(7, TUESDAY)
        self.assertLessEqual(len(token), 64)
        self.assertRegex(token, r"^[A-Za-z0-9_-]+$")
        self.assertEqual(
            read_link_token(token, TUESDAY + datetime.timedelta(days=1)), 7
        )
        self.assertIsNone(read_link_token(token, TUESDAY + datetime.timedelta(days=3)))
        self.assertIsNone(read_link_token(token.replace("7_", "8_", 1), TUESDAY))
        self.assertIsNone(read_link_token("nonsense", TUESDAY))

    def test_commands(self) -> None:
        self.assertEqual(command_text("/stop@TanachStudyBot"), "stop")
        self.assertEqual(command_text("done"), "done")


@ON
class TelegramWebhookTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.sender = FakeTelegramSender()
        for target, value in (
            ("web.views.webhooks._telegram_send", self.sender.send_text),
            ("web.views.webhooks._now", mock.Mock(return_value=TUESDAY)),
        ):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def post(self, body: str, secret: str = SECRET) -> int:
        return self.client.post(
            "/hooks/telegram/",
            body,
            content_type="application/json",
            headers={"X-Telegram-Bot-Api-Secret-Token": secret},
        ).status_code

    def test_wrong_secret_is_refused(self) -> None:
        self.assertEqual(self.post(update("done"), secret="nope"), 403)
        with override_settings(TELEGRAM_WEBHOOK_SECRET=""):
            self.assertEqual(self.post(update("done"), secret=""), 403)

    def test_start_links_the_chat(self) -> None:
        user = learner()
        self.assertEqual(self.post(update(f"/start {link_token(user.pk)}")), 200)
        row = LearnerSettings.objects.get(user=user)
        self.assertEqual((row.telegram_chat_id, row.telegram_enabled), (CHAT, True))
        self.assertIn("Connected", self.sender.texts[0][1])

    def test_a_chat_moves_to_its_new_owner(self) -> None:
        learner("avi", chat=CHAT)
        dina = learner()
        self.post(update(f"/start {link_token(dina.pk)}"))
        self.assertEqual(
            list(
                LearnerSettings.objects.filter(telegram_chat_id=CHAT).values_list(
                    "user__username", flat=True
                )
            ),
            ["dina"],
        )

    def test_bad_start_and_strangers(self) -> None:
        self.post(update("/start forged_1_x"))
        self.post(update("hello"))
        self.assertEqual(len(self.sender.texts), 2)
        self.assertIn("Connect Telegram", self.sender.texts[1][1])
        self.assertFalse(LearnerSettings.objects.exclude(telegram_chat_id="").exists())
        self.assertEqual(InboundMessage.objects.get().body, "")

    def test_done_and_stop(self) -> None:
        user = learner(chat=CHAT)
        self.post(update("done"))
        self.assertEqual(UnitCompletion.objects.filter(user=user).count(), 1)
        self.post(update("/stop"))
        self.assertFalse(LearnerSettings.objects.get().telegram_enabled)
        self.assertIn("won't get more Telegram messages", self.sender.texts[-1][1])

    def test_groups_are_ignored(self) -> None:
        learner(chat=CHAT)
        self.post(update("done", kind="group"))
        self.assertEqual(self.sender.texts, [])

    def test_nothing_on_shabbat(self) -> None:
        user = learner()
        with mock.patch("web.views.webhooks._now", return_value=SHABBAT):
            self.post(update(f"/start {link_token(user.pk)}"))
            self.post(update("done"))
        self.assertEqual(self.sender.texts, [])
        self.assertEqual(LearnerSettings.objects.get().telegram_chat_id, CHAT)

    @override_settings(TELEGRAM_ENABLED=False)
    def test_off_is_a_404(self) -> None:
        self.assertEqual(self.post(update("done")), 404)


@ON
class DailyTelegramTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.user = learner(chat=CHAT)
        self.sender = FakeTelegramSender()

    def test_daily_message(self) -> None:
        report = send_due_texts(Channel.TELEGRAM, TUESDAY, self.sender.send_text)
        self.assertEqual(report.sent, [CHAT])
        self.assertIn("Yehoshua 3", self.sender.texts[0][1])
        self.assertEqual(LearnerSettings.objects.get().last_telegram_on, D(2026, 12, 8))
        shabbat = send_due_texts(
            Channel.TELEGRAM, utc(2026, 12, 12, 12, 35), self.sender.send_text
        )
        self.assertEqual(shabbat.sent, [])

    def test_command(self) -> None:
        out = io.StringIO()
        with mock.patch(
            "tssite.management.commands.send_daily_messages.default_telegram_sender",
            return_value=self.sender,
        ):
            call_command(
                "send_daily_messages",
                "--channel",
                "telegram",
                "--now",
                TUESDAY.isoformat(),
                stdout=out,
            )
        self.assertIn("sent 1", out.getvalue())
        with override_settings(TELEGRAM_ENABLED=False), self.assertRaises(CommandError):
            call_command("send_daily_messages", "--channel", "telegram", stdout=out)


@ON
class TelegramSettingsTests(TestCase):
    def test_page_link_and_disconnect(self) -> None:
        user = learner()
        self.client.force_login(user)
        page = self.client.get("/accounts/reminders/")
        self.assertContains(page, "https://t.me/TanachStudyBot?start=")
        self.assertIn(link_url(user.pk).split("?")[0], page.content.decode())
        LearnerSettings.objects.update(telegram_chat_id=CHAT, telegram_enabled=True)
        self.client.post(
            "/accounts/reminders/telegram/", {"time": "21:00", "enabled": "on"}
        )
        row = LearnerSettings.objects.get()
        self.assertEqual(
            (row.telegram_time, row.telegram_enabled), (datetime.time(21, 0), True)
        )
        self.client.post("/accounts/reminders/telegram/", {"action": "remove"})
        self.assertEqual(LearnerSettings.objects.get().telegram_chat_id, "")

    @override_settings(TELEGRAM_ENABLED=False)
    def test_off_by_default(self) -> None:
        self.client.force_login(learner())
        self.assertNotContains(self.client.get("/accounts/reminders/"), "t.me/")
        self.assertEqual(
            self.client.post("/accounts/reminders/telegram/", {}).status_code, 404
        )
