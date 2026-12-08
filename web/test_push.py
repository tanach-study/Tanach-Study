"""Spec 70: devices, the daily push and its senders. Nothing reaches the network."""

import datetime
import io
import json
from unittest import mock

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.progress.api import Device, LearnerSettings
from tssite.reminders.api import (
    FakePushSender,
    FcmSender,
    PushMessage,
    WebPushSender,
    send_due_push,
    vapid_public_key,
)
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


# Tuesday December 8, 2026, 7:05 AM in New York (reminder time 7:00)
TUESDAY = utc(2026, 12, 8, 12, 5)
SHABBAT = utc(2026, 12, 12, 12, 5)
ON = override_settings(PUSH_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)


def learner_with_device(username: str = "dina", token: str = "tok-12345") -> User:
    user = make_learner(username)
    LearnerSettings.objects.create(
        user=user, timezone="America/New_York", reminder_time=datetime.time(7, 0)
    )
    Schedule.objects.create(
        owner=user,
        name="All of Nach",
        track="nach",
        start_date=D(2026, 12, 6),
        timezone="America/New_York",
    )
    Device.objects.create(user=user, platform="ios", push_token=token)
    return user


def pem_ec() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


class FakeResponse:
    def __init__(self, status: int, data: bytes = b"{}") -> None:
        self.status = status
        self.data = data
        self.headers = {"Location": "https://push.example/msg/1"}


@ON
class DeviceEndpointTests(TestCase):
    def setUp(self) -> None:
        self.user = make_learner()

    def post(self, path: str, body: dict[str, str]) -> int:
        return self.client.post(path, body, content_type="application/json").status_code

    def test_register_is_private_and_idempotent(self) -> None:
        body = {"platform": "android", "token": "fcm-token-abc"}
        self.assertEqual(self.post("/accounts/devices/", body), 401)
        self.client.force_login(self.user)
        self.assertEqual(self.post("/accounts/devices/", body), 201)
        self.assertEqual(self.post("/accounts/devices/", body), 200)
        self.assertEqual(Device.objects.count(), 1)
        self.assertEqual(
            self.post("/accounts/devices/", {"platform": "fax", "token": "x" * 9}), 400
        )
        response = self.client.post(
            "/accounts/devices/remove/",
            {"token": "fcm-token-abc"},
            content_type="application/json",
        )
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(Device.objects.get().enabled)
        # Registering again switches it back on
        self.post("/accounts/devices/", body)
        self.assertTrue(Device.objects.get().enabled)

    def test_another_learner_cannot_remove_my_device(self) -> None:
        Device.objects.create(user=self.user, platform="ios", push_token="mine-123")
        self.client.force_login(make_learner("other"))
        self.post("/accounts/devices/remove/", {"token": "mine-123"})
        self.assertTrue(Device.objects.get().enabled)

    def test_the_reminders_page_offers_notifications(self) -> None:
        self.client.force_login(self.user)
        with override_settings(WEB_PUSH_VAPID_PRIVATE_KEY=pem_ec()):
            page = self.client.get("/accounts/reminders/")
        self.assertContains(page, "Notifications on this device")
        self.assertContains(page, "push.js")

    @override_settings(PUSH_ENABLED=False)
    def test_off_by_default(self) -> None:
        self.client.force_login(self.user)
        body = {"platform": "ios", "token": "tok-12345"}
        self.assertEqual(self.post("/accounts/devices/", body), 404)
        self.assertEqual(self.client.get("/accounts/push/latest/").status_code, 404)
        self.assertNotContains(
            self.client.get("/accounts/reminders/"), "Notifications on this device"
        )
        with self.assertRaises(CommandError):
            call_command("send_daily_push", stdout=io.StringIO())

    def test_the_service_worker_shows_pushes(self) -> None:
        worker = self.client.get("/sw.js").content.decode()
        self.assertIn("addEventListener('push'", worker)
        self.assertIn("/accounts/push/latest/", worker)


@ON
class DailyPushTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.user = learner_with_device()
        self.sender = FakePushSender()

    def test_once_a_day_at_their_time(self) -> None:
        self.assertEqual(send_due_push(utc(2026, 12, 8, 11, 55), self.sender).sent, [])
        report = send_due_push(TUESDAY, self.sender)
        self.assertEqual(len(report.sent), 1)
        platform, token, message = self.sender.sent[0]
        self.assertEqual((platform, token), ("ios", "tok-12345"))
        self.assertEqual(message.title, "Today: Yehoshua 3")
        later = send_due_push(TUESDAY + datetime.timedelta(minutes=15), self.sender)
        self.assertEqual(later.skipped, {"already sent today": 1})
        self.assertEqual(Device.objects.get().last_push_on, D(2026, 12, 8))

    def test_nothing_on_shabbat(self) -> None:
        report = send_due_push(SHABBAT, self.sender)
        self.assertEqual(report.sent, [])
        self.assertEqual(report.skipped, {"nothing to learn today": 1})

    def test_a_dead_token_switches_the_device_off(self) -> None:
        self.sender.gone.add("tok-12345")
        send_due_push(TUESDAY, self.sender)
        self.assertFalse(Device.objects.get().enabled)

    def test_a_failure_is_tried_again(self) -> None:
        self.sender.fail = True
        with self.assertLogs("tssite.reminders.push_daily", "ERROR"):
            self.assertEqual(len(send_due_push(TUESDAY, self.sender).failed), 1)
        self.assertIsNone(Device.objects.get().last_push_on)
        self.sender.fail = False
        later = send_due_push(TUESDAY + datetime.timedelta(minutes=15), self.sender)
        self.assertEqual(len(later.sent), 1)

    def test_dry_run_command(self) -> None:
        out = io.StringIO()
        call_command(
            "send_daily_push", "--dry-run", "--now", TUESDAY.isoformat(), stdout=out
        )
        self.assertIn("would send 1", out.getvalue())
        self.assertIsNone(Device.objects.get().last_push_on)

    def test_latest_is_what_a_browser_shows(self) -> None:
        self.client.force_login(self.user)
        with mock.patch("django.utils.timezone.now", return_value=TUESDAY):
            data = self.client.get("/accounts/push/latest/").json()
        self.assertEqual(data["title"], "Today: Yehoshua 3")
        self.assertTrue(data["url"].startswith("/accounts/today/"))


class SenderTests(TestCase):
    MESSAGE = PushMessage("Today: Yehoshua 3", "Tap to listen.", "/accounts/today/")

    def test_web_push_is_signed_with_vapid_and_has_no_payload(self) -> None:
        private = pem_ec()
        sender = WebPushSender(private, "mailto:info@example.com")
        self.assertEqual(len(vapid_public_key(private)), 87)
        subscription = json.dumps(
            {
                "endpoint": "https://push.example/abc",
                "keys": {"p256dh": "x", "auth": "y"},
            }
        )
        with mock.patch.object(
            sender.http, "request", return_value=FakeResponse(201)
        ) as request:
            sender.send("web", subscription, self.MESSAGE)
        args, kwargs = request.call_args
        self.assertEqual(args[:2], ("POST", "https://push.example/abc"))
        self.assertEqual(kwargs["body"], b"")
        auth = kwargs["headers"]["Authorization"]
        token = auth.split("t=")[1].split(",")[0]
        loaded = serialization.load_pem_private_key(private.encode(), password=None)
        assert isinstance(loaded, ec.EllipticCurvePrivateKey)
        claims = jwt.decode(
            token,
            loaded.public_key(),
            algorithms=["ES256"],
            audience="https://push.example",
        )
        self.assertEqual(claims["sub"], "mailto:info@example.com")

    def test_fcm_gets_a_token_then_sends(self) -> None:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        sender = FcmSender(
            json.dumps(
                {
                    "project_id": "tanach-study",
                    "client_email": "push@tanach-study.iam.example",
                    "private_key": pem,
                }
            )
        )
        replies = [
            FakeResponse(200, b'{"access_token": "at", "expires_in": 3600}'),
            FakeResponse(200, b'{"name": "projects/tanach-study/messages/1"}'),
        ]
        with mock.patch.object(sender.http, "request", side_effect=replies) as request:
            name = sender.send("android", "device-token", self.MESSAGE)
        self.assertEqual(name, "projects/tanach-study/messages/1")
        send_call = request.call_args_list[1]
        self.assertIn("/projects/tanach-study/messages:send", send_call.args[1])
        body = json.loads(send_call.kwargs["body"])
        self.assertEqual(body["message"]["token"], "device-token")
        self.assertEqual(send_call.kwargs["headers"]["Authorization"], "Bearer at")
