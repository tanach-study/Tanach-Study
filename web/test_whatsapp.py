"""Spec 22: the WhatsApp group link, the personal daily message, "done", and the
webhook. Nothing reaches the network: a fake sender records what would go out."""

import datetime
import hashlib
import hmac
import io
import json
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings

from tssite.progress.api import LearnerSettings, UnitCompletion
from tssite.reminders.api import (
    Channel,
    FakeSender,
    InboundMessage,
    OutboundMessage,
    answer_pending,
    apply_status,
    handle_message,
    normalize_number,
    parse_intent,
    parse_webhook,
    prune_bodies,
    send_due_whatsapp,
)
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
NUMBER = "+14155550123"
SECRET = "app-secret"


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


# Tuesday December 8, 2026, 7:35 AM in New York (the message is at 7:30)
TUESDAY = utc(2026, 12, 8, 12, 35)
# Shabbat, December 12, 2026, 10 AM in New York
SHABBAT = utc(2026, 12, 12, 15, 0)
SUNDAY = utc(2026, 12, 13, 15, 0)

ON = override_settings(
    WHATSAPP_ENABLED=True,
    WHATSAPP_APP_SECRET=SECRET,
    WHATSAPP_VERIFY_TOKEN="verify-me",
    WHATSAPP_PHONE_NUMBER_ID="123",
    WHATSAPP_ACCESS_TOKEN="token",
    REMINDER_SITE_URL="https://www.example.com",
    **GOOGLE_ON,
    **CDN_STORAGE,
)


def learner_on_whatsapp(username: str = "dina", number: str = NUMBER) -> User:
    user = make_learner(username)
    LearnerSettings.objects.create(
        user=user,
        timezone="America/New_York",
        whatsapp_number=number,
        whatsapp_opt_in_at=utc(2026, 12, 1, 12, 0),
        whatsapp_enabled=True,
        whatsapp_time=datetime.time(7, 30),
    )
    Schedule.objects.create(
        owner=user,
        name="All of Nach",
        track="nach",
        start_date=D(2026, 12, 6),
        timezone="America/New_York",
    )
    return user


class ParseTests(TestCase):
    def test_intents(self) -> None:
        for text in ("done", "Done!", " DONE ", "dun", "סיימתי", "סיימתי!", "✅"):
            self.assertEqual(parse_intent(text), "done", text)
        for text in ("stop", "STOP.", "Stop all", "עצור", "unsubscribe"):
            self.assertEqual(parse_intent(text), "stop", text)
        for text in ("help", "?", "עזרה"):
            self.assertEqual(parse_intent(text), "help", text)
        self.assertEqual(
            parse_intent("Why did Gideon ask for a second sign with the fleece?"),
            "question",
        )
        self.assertEqual(parse_intent("thanks"), "unknown")
        self.assertEqual(parse_intent(""), "unknown")

    def test_numbers(self) -> None:
        self.assertEqual(normalize_number("+1 (415) 555-0123"), NUMBER)
        self.assertEqual(normalize_number("14155550123"), NUMBER)
        self.assertEqual(normalize_number("972 50 123 4567"), "+972501234567")
        self.assertIsNone(normalize_number("555-0123"))
        self.assertIsNone(normalize_number("hello"))
        self.assertIsNone(normalize_number(""))

    def test_the_webhook_body(self) -> None:
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "14155550123",
                                        "id": "wamid.1",
                                        "type": "text",
                                        "text": {"body": "done"},
                                    },
                                    {"from": "14155550123", "type": "image"},
                                ],
                                "statuses": [{"id": "wamid.9", "status": "read"}],
                            }
                        }
                    ]
                }
            ]
        }
        incoming, statuses = parse_webhook(payload)
        self.assertEqual([(m.number, m.body) for m in incoming], [(NUMBER, "done")])
        self.assertEqual(
            [(s.provider_id, s.status) for s in statuses], [("wamid.9", "read")]
        )
        self.assertEqual(parse_webhook("nonsense"), ([], []))
        self.assertEqual(parse_webhook({"entry": [5, {"changes": "x"}]}), ([], []))


@ON
class DailyMessageTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.user = learner_on_whatsapp()
        self.sender = FakeSender()

    def test_the_message(self) -> None:
        report = send_due_whatsapp(TUESDAY, self.sender)
        self.assertEqual(report.sent, [NUMBER])
        self.assertEqual(
            self.sender.templates,
            [
                (
                    NUMBER,
                    "tanach_daily",
                    ("Yehoshua 3", "https://www.example.com/accounts/today/"),
                )
            ],
        )
        row = OutboundMessage.objects.get()
        self.assertEqual(
            (row.user, row.channel, row.kind, row.status, row.day, row.provider_id),
            (self.user, "whatsapp", "daily", "sent", D(2026, 12, 8), "fake-t-1"),
        )
        self.assertEqual(
            LearnerSettings.objects.get(user=self.user).last_whatsapp_on, D(2026, 12, 8)
        )

    def test_once_a_day_and_at_their_time(self) -> None:
        self.assertEqual(
            send_due_whatsapp(utc(2026, 12, 8, 12, 25), self.sender).sent, []
        )
        send_due_whatsapp(TUESDAY, self.sender)
        later = send_due_whatsapp(TUESDAY + datetime.timedelta(minutes=15), self.sender)
        self.assertEqual(later.skipped, {"already sent today": 1})
        self.assertEqual(len(self.sender.templates), 1)

    def test_nothing_on_shabbat_or_before_the_start(self) -> None:
        report = send_due_whatsapp(utc(2026, 12, 12, 12, 35), self.sender)
        self.assertEqual(report.sent, [])
        self.assertTrue(any("no class today" in key for key in report.skipped))
        self.assertEqual(self.sender.templates, [])

    def test_friday_goes_by_noon(self) -> None:
        LearnerSettings.objects.update(whatsapp_time=datetime.time(18, 0))
        # Friday December 11: 4:30 PM is after the noon cutoff window; 12:05 is in
        self.assertEqual(
            len(send_due_whatsapp(utc(2026, 12, 11, 17, 5), self.sender).sent), 1
        )

    def test_a_failure_is_recorded_and_retried(self) -> None:
        self.sender.fail = True
        report = send_due_whatsapp(TUESDAY, self.sender)
        self.assertEqual(report.failed, [NUMBER])
        row = OutboundMessage.objects.get()
        self.assertEqual(row.status, "failed")
        self.assertIn("down", row.error)
        self.assertIsNone(LearnerSettings.objects.get(user=self.user).last_whatsapp_on)
        self.sender.fail = False
        again = send_due_whatsapp(TUESDAY + datetime.timedelta(minutes=15), self.sender)
        self.assertEqual(again.sent, [NUMBER])

    def test_who_is_left_out(self) -> None:
        LearnerSettings.objects.update(whatsapp_enabled=False)
        self.assertEqual(send_due_whatsapp(TUESDAY, self.sender).sent, [])
        LearnerSettings.objects.update(whatsapp_enabled=True, whatsapp_opt_in_at=None)
        self.assertEqual(send_due_whatsapp(TUESDAY, self.sender).sent, [])
        LearnerSettings.objects.update(
            whatsapp_opt_in_at=utc(2026, 12, 1, 0, 0), whatsapp_number=""
        )
        self.assertEqual(send_due_whatsapp(TUESDAY, self.sender).sent, [])

    @override_settings(WHATSAPP_DAILY_CAP=1)
    def test_the_daily_cap(self) -> None:
        learner_on_whatsapp("eli", "+14155550124")
        report = send_due_whatsapp(TUESDAY, self.sender)
        self.assertEqual(len(report.sent), 1)
        self.assertEqual(report.skipped, {"daily cap reached": 1})
        # the one left out is not marked sent, so the next run takes it
        self.assertEqual(
            LearnerSettings.objects.filter(last_whatsapp_on__isnull=True).count(), 1
        )

    def test_dry_run_sends_nothing(self) -> None:
        report = send_due_whatsapp(TUESDAY, self.sender, dry_run=True)
        self.assertEqual(report.sent, [NUMBER])
        self.assertEqual(self.sender.templates, [])
        self.assertFalse(OutboundMessage.objects.exists())

    def test_delivery_receipts_never_go_backwards(self) -> None:
        send_due_whatsapp(TUESDAY, self.sender)
        apply_status("fake-t-1", "read")
        apply_status("fake-t-1", "delivered")
        apply_status("fake-t-1", "sent")
        self.assertEqual(OutboundMessage.objects.get().status, "read")
        apply_status("fake-t-1", "failed")
        self.assertEqual(OutboundMessage.objects.get().status, "failed")
        apply_status("nobody", "read")
        apply_status("fake-t-1", "typing")

    def test_the_command(self) -> None:
        out = io.StringIO()
        call_command(
            "send_daily_whatsapp",
            "--dry-run",
            "--now",
            "2026-12-08T12:35:00Z",
            stdout=out,
        )
        self.assertIn("would send 1", out.getvalue())
        with (
            override_settings(WHATSAPP_ENABLED=False),
            self.assertRaises(CommandError),
        ):
            call_command("send_daily_whatsapp", stdout=io.StringIO())
        with self.assertRaises(CommandError):
            call_command(
                "send_daily_whatsapp", "--dry-run", "--now", "2026-12-08T12:35"
            )

    def test_the_command_sends(self) -> None:
        out = io.StringIO()
        with mock.patch(
            "tssite.management.commands.send_daily_whatsapp.default_whatsapp_sender",
            return_value=self.sender,
        ):
            call_command(
                "send_daily_whatsapp", "--now", "2026-12-08T12:35:00Z", stdout=out
            )
        self.assertIn("sent 1, failed 0", out.getvalue())
        self.assertEqual(len(self.sender.templates), 1)


@ON
class DoneTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.user = learner_on_whatsapp()
        self.sender = FakeSender()

    def reply(self, body: str, now: datetime.datetime = TUESDAY) -> str | None:
        return handle_message(NUMBER, body, now, self.sender).text

    def test_done_marks_today_learned(self) -> None:
        text = self.reply("done")
        self.assertEqual(text, "Marked: Yehoshua 3. Streak 1 day.")
        self.assertEqual(self.sender.texts, [(NUMBER, text)])
        completion = UnitCompletion.objects.get()
        self.assertEqual(completion.user, self.user)
        message = InboundMessage.objects.get()
        self.assertEqual(
            (message.user, message.parsed_intent, message.body),
            (self.user, "done", "done"),
        )
        self.assertIsNotNone(message.handled_at)

    def test_done_twice_does_not_count_twice(self) -> None:
        self.reply("done")
        text = self.reply("סיימתי")
        self.assertEqual(text, "Already marked: Yehoshua 3. Streak 1 day.")
        self.assertEqual(UnitCompletion.objects.count(), 1)

    def test_stop_turns_it_off(self) -> None:
        text = self.reply("STOP")
        assert text is not None
        self.assertIn("unsubscribed", text)
        self.assertFalse(LearnerSettings.objects.get(user=self.user).whatsapp_enabled)
        self.assertEqual(send_due_whatsapp(TUESDAY, FakeSender()).sent, [])

    def test_help_and_hebrew_help(self) -> None:
        text = self.reply("help")
        assert text is not None
        self.assertIn("Reply *done*", text)
        hebrew = self.reply("עזרה")
        assert hebrew is not None
        self.assertIn("סיימתי", hebrew)

    def test_a_question_is_kept_for_ask(self) -> None:
        text = self.reply("Why did Gideon ask for a second sign with the fleece?")
        assert text is not None
        self.assertIn("kept it", text)
        message = InboundMessage.objects.get()
        self.assertEqual(message.parsed_intent, "question")
        self.assertIn("Gideon", message.body)

    def test_a_stranger_gets_a_generic_answer_and_is_only_hashed(self) -> None:
        result = handle_message(
            "+972501234567", "hello there my friend", TUESDAY, self.sender
        )
        assert result.text is not None
        self.assertIn("isn't linked", result.text)
        message = InboundMessage.objects.get()
        self.assertIsNone(message.user)
        self.assertEqual(message.body, "")
        self.assertEqual(len(message.from_number_hash), 64)
        self.assertNotIn("972501234567", message.from_number_hash)
        self.assertFalse(UnitCompletion.objects.exists())

    def test_a_bad_number_is_ignored(self) -> None:
        self.assertIsNone(handle_message("12", "done", TUESDAY, self.sender).text)
        self.assertFalse(InboundMessage.objects.exists())
        self.assertEqual(self.sender.texts, [])

    def test_on_shabbat_it_is_stored_and_answered_after(self) -> None:
        self.assertIsNone(self.reply("done", SHABBAT))
        self.assertEqual(self.sender.texts, [])
        pending = InboundMessage.objects.get()
        self.assertIsNone(pending.handled_at)
        self.assertFalse(UnitCompletion.objects.exists())
        self.assertEqual(answer_pending(SHABBAT, self.sender), 0)
        self.assertEqual(answer_pending(SUNDAY, self.sender), 1)
        self.assertEqual(len(self.sender.texts), 1)
        pending.refresh_from_db()
        self.assertIsNotNone(pending.handled_at)
        self.assertEqual(answer_pending(SUNDAY, self.sender), 0)

    def test_stop_on_shabbat_is_honoured_at_once(self) -> None:
        self.assertIsNone(self.reply("stop", SHABBAT))
        self.assertFalse(LearnerSettings.objects.get(user=self.user).whatsapp_enabled)
        self.assertEqual(self.sender.texts, [])
        answer_pending(SUNDAY, self.sender)
        self.assertEqual(len(self.sender.texts), 1)

    def test_old_bodies_are_emptied(self) -> None:
        old = InboundMessage.objects.create(
            channel=Channel.WHATSAPP,
            user=self.user,
            body="a question",
            created_at=utc(2026, 8, 1, 0, 0),
        )
        recent = InboundMessage.objects.create(
            channel=Channel.WHATSAPP,
            user=self.user,
            body="recent",
            created_at=utc(2026, 12, 1, 0, 0),
        )
        self.assertEqual(prune_bodies(TUESDAY), 1)
        old.refresh_from_db()
        recent.refresh_from_db()
        self.assertEqual((old.body, recent.body), ("", "recent"))
        out = io.StringIO()
        call_command("prune_messages", stdout=out)
        self.assertIn("emptied", out.getvalue())

    def test_deleting_the_account_empties_their_messages(self) -> None:
        self.reply("Why did Gideon ask for a second sign with the fleece?")
        self.user.delete()
        message = InboundMessage.objects.get()
        self.assertEqual((message.body, message.user), ("", None))


def signed(payload: object) -> tuple[bytes, str]:
    body = json.dumps(payload).encode()
    digest = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, f"sha256={digest}"


def text_payload(number: str, body: str) -> dict[str, object]:
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": number.lstrip("+"),
                                    "id": "wamid.1",
                                    "type": "text",
                                    "text": {"body": body},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }


@ON
class WebhookTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.user = learner_on_whatsapp()
        self.sender = FakeSender()
        self.client = Client(enforce_csrf_checks=True)
        for target, value in (
            ("web.views.webhooks._sender", lambda: self.sender),
            ("web.views.webhooks._now", lambda: TUESDAY),
        ):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def post(self, payload: object, signature: str | None = None) -> int:
        body, header = signed(payload)
        response = self.client.post(
            "/hooks/whatsapp/",
            data=body,
            content_type="application/json",
            headers={
                "X-Hub-Signature-256": signature if signature is not None else header
            },
        )
        return response.status_code

    def test_meta_verifies_the_address(self) -> None:
        response = self.client.get(
            "/hooks/whatsapp/",
            {
                "hub.mode": "subscribe",
                "hub.verify_token": "verify-me",
                "hub.challenge": "1158201444",
            },
        )
        self.assertEqual((response.status_code, response.content), (200, b"1158201444"))
        wrong = self.client.get(
            "/hooks/whatsapp/",
            {"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1"},
        )
        self.assertEqual(wrong.status_code, 403)

    def test_a_signed_done_marks_it_and_replies(self) -> None:
        self.assertEqual(self.post(text_payload(NUMBER, "done")), 200)
        self.assertEqual(UnitCompletion.objects.count(), 1)
        self.assertEqual(self.sender.texts[0][1], "Marked: Yehoshua 3. Streak 1 day.")

    def test_a_bad_or_missing_signature_is_refused(self) -> None:
        self.assertEqual(self.post(text_payload(NUMBER, "done"), "sha256=00"), 403)
        self.assertEqual(self.post(text_payload(NUMBER, "done"), ""), 403)
        self.assertFalse(UnitCompletion.objects.exists())
        self.assertFalse(InboundMessage.objects.exists())

    def test_bad_json_is_a_400(self) -> None:
        body = b"{not json"
        header = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        response = self.client.post(
            "/hooks/whatsapp/",
            data=body,
            content_type="application/json",
            headers={"X-Hub-Signature-256": header},
        )
        self.assertEqual(response.status_code, 400)

    def test_delivery_receipts_update_the_message(self) -> None:
        send_due_whatsapp(TUESDAY, self.sender)
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "statuses": [{"id": "fake-t-1", "status": "delivered"}]
                            }
                        }
                    ]
                }
            ]
        }
        self.assertEqual(self.post(payload), 200)
        self.assertEqual(OutboundMessage.objects.get().status, "delivered")

    def test_a_failing_reply_still_answers_200(self) -> None:
        self.sender.fail = True
        self.assertEqual(self.post(text_payload(NUMBER, "done")), 200)
        self.assertEqual(InboundMessage.objects.count(), 1)

    def test_never_cached(self) -> None:
        response = self.client.get("/hooks/whatsapp/")
        self.assertIn("no-cache", response.headers["Cache-Control"])

    @override_settings(WHATSAPP_ENABLED=False)
    def test_off_means_not_found(self) -> None:
        self.assertEqual(self.client.get("/hooks/whatsapp/").status_code, 404)
        self.assertEqual(self.post(text_payload(NUMBER, "done")), 404)


@ON
class LinkingTests(TestCase):
    def setUp(self) -> None:
        self.user = make_learner("dina")
        LearnerSettings.objects.create(user=self.user, timezone="America/New_York")
        self.client.force_login(self.user)
        self.sender = FakeSender()
        for target, value in (
            ("web.views.whatsapp._sender", lambda: self.sender),
            ("web.views.whatsapp._now", lambda: TUESDAY),
        ):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def code(self) -> str:
        return self.sender.templates[-1][2][0]

    def test_link_a_number_with_a_code(self) -> None:
        response = self.client.post(
            "/accounts/reminders/whatsapp/", {"number": "+1 415 555 0123"}
        )
        self.assertRedirects(
            response,
            "/accounts/reminders/?wa=sent#whatsapp",
            fetch_redirect_response=False,
        )
        self.assertEqual(self.sender.templates[0][:2], (NUMBER, "tanach_code"))
        self.assertEqual(len(self.code()), 6)
        page = self.client.get("/accounts/reminders/?wa=sent")
        self.assertContains(page, "6-digit code")
        self.assertContains(page, 'name="code"')
        response = self.client.post(
            "/accounts/reminders/whatsapp/verify/", {"code": self.code()}
        )
        self.assertEqual(response.status_code, 302)
        learner = LearnerSettings.objects.get(user=self.user)
        self.assertEqual(learner.whatsapp_number, NUMBER)
        self.assertEqual(learner.whatsapp_opt_in_at, TUESDAY)
        self.assertTrue(learner.whatsapp_enabled)
        self.assertContains(
            self.client.get("/accounts/reminders/"),
            "number ending <strong>0123</strong>",
        )

    def test_a_wrong_code_five_times_burns_it(self) -> None:
        self.client.post("/accounts/reminders/whatsapp/", {"number": NUMBER})
        right = self.code()
        wrong = "000000" if right != "000000" else "111111"
        for _ in range(5):
            self.client.post("/accounts/reminders/whatsapp/verify/", {"code": wrong})
        response = self.client.post(
            "/accounts/reminders/whatsapp/verify/", {"code": right}
        )
        self.assertIn("wa=expired", response.headers["Location"])
        self.assertEqual(
            LearnerSettings.objects.get(user=self.user).whatsapp_number, ""
        )

    def test_a_code_without_asking_for_one(self) -> None:
        response = self.client.post(
            "/accounts/reminders/whatsapp/verify/", {"code": "123456"}
        )
        self.assertIn("wa=expired", response.headers["Location"])

    def test_a_bad_number_sends_nothing(self) -> None:
        response = self.client.post("/accounts/reminders/whatsapp/", {"number": "abc"})
        self.assertIn("wa=badnumber", response.headers["Location"])
        self.assertEqual(self.sender.templates, [])

    def test_one_code_a_minute(self) -> None:
        self.client.post("/accounts/reminders/whatsapp/", {"number": NUMBER})
        response = self.client.post("/accounts/reminders/whatsapp/", {"number": NUMBER})
        self.assertIn("wa=wait", response.headers["Location"])
        self.assertEqual(len(self.sender.templates), 1)

    def test_a_number_belongs_to_one_learner(self) -> None:
        learner_on_whatsapp("eli")
        response = self.client.post("/accounts/reminders/whatsapp/", {"number": NUMBER})
        self.assertIn("wa=taken", response.headers["Location"])
        self.assertEqual(self.sender.templates, [])

    def test_a_failed_send_says_so(self) -> None:
        self.sender.fail = True
        response = self.client.post("/accounts/reminders/whatsapp/", {"number": NUMBER})
        self.assertIn("wa=failed", response.headers["Location"])
        self.assertEqual(OutboundMessage.objects.get().status, "failed")

    def test_change_the_time_switch_off_and_remove(self) -> None:
        LearnerSettings.objects.filter(user=self.user).update(
            whatsapp_number=NUMBER, whatsapp_opt_in_at=TUESDAY, whatsapp_enabled=True
        )
        self.client.post(
            "/accounts/reminders/whatsapp/settings/", {"time": "06:00", "enabled": "on"}
        )
        learner = LearnerSettings.objects.get(user=self.user)
        self.assertEqual(
            (learner.whatsapp_time, learner.whatsapp_enabled),
            (datetime.time(6, 0), True),
        )
        self.client.post("/accounts/reminders/whatsapp/settings/", {"time": "bogus"})
        learner.refresh_from_db()
        self.assertEqual(
            (learner.whatsapp_time, learner.whatsapp_enabled),
            (datetime.time(6, 0), False),
        )
        self.client.post("/accounts/reminders/whatsapp/settings/", {"action": "remove"})
        learner.refresh_from_db()
        self.assertEqual(
            (learner.whatsapp_number, learner.whatsapp_opt_in_at), ("", None)
        )

    def test_signed_out_is_sent_to_sign_in(self) -> None:
        self.client.logout()
        response = self.client.post("/accounts/reminders/whatsapp/", {"number": NUMBER})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.headers["Location"])
        self.assertEqual(self.sender.templates, [])

    @override_settings(WHATSAPP_ENABLED=False)
    def test_off_means_not_found_and_no_form(self) -> None:
        for path in ("", "verify/", "settings/"):
            self.assertEqual(
                self.client.post(
                    f"/accounts/reminders/whatsapp/{path}", {}
                ).status_code,
                404,
            )
        self.assertNotContains(
            self.client.get("/accounts/reminders/"), "Your WhatsApp number"
        )


@override_settings(**GOOGLE_ON)
class GroupLinkTests(TestCase):
    """Layer 1 needs no API: the link shows wherever it is offered."""

    URL = "https://chat.whatsapp.com/EXAMPLE"

    def test_with_the_link_set(self) -> None:
        user = make_learner("dina")
        LearnerSettings.objects.create(user=user)
        self.client.force_login(user)
        with override_settings(WHATSAPP_GROUP_URL=self.URL):
            for path in ("/signup/", "/accounts/today/", "/accounts/reminders/"):
                self.assertContains(self.client.get(path), f'href="{self.URL}"')
                self.assertContains(self.client.get(path), "Join the WhatsApp group")

    def test_without_it_there_is_no_button(self) -> None:
        user = make_learner("dina")
        LearnerSettings.objects.create(user=user)
        self.client.force_login(user)
        with override_settings(WHATSAPP_GROUP_URL=""):
            for path in ("/signup/", "/accounts/today/", "/accounts/reminders/"):
                self.assertNotContains(self.client.get(path), "Join the WhatsApp group")

    def test_other_pages_do_not_carry_it(self) -> None:
        with override_settings(WHATSAPP_GROUP_URL=self.URL):
            self.assertNotContains(
                self.client.get("/contact/"), "Join the WhatsApp group"
            )
