"""The Ask page, its JSON endpoints, Ask a teacher and the captcha hook (spec 52)."""

import datetime
from unittest import mock

from allauth.account.models import EmailAddress
from django.core import mail, signing
from django.core.cache import cache
from django.test import TestCase, override_settings

from tssite.ask.api import (
    AskResult,
    Listen,
    Question,
    TeacherQuestion,
    quiet_time,
    replace_chunks,
    send_teacher_answers,
    whatsapp_reply,
)
from tssite.ask.api import Passage as P
from tssite.core.captcha import captcha_ok
from tssite.people.api import Teacher
from tssite.testing import GOOGLE_ON, make_learner, make_recording

ON: dict[str, object] = {"ASK_ENABLED": True, "ASK_PROVIDER": "fake"}
QUESTION = "Why was Gideon threshing in a winepress?"


def seed() -> int:
    teacher = Teacher.objects.create(
        title="R.", fname="Joey", lname="Mizrachi", short_bio="", long_bio=""
    )
    recording = make_recording(section="shofetim", unit="6", teacher=teacher)
    replace_chunks(
        recording.pk,
        [P(760_000, 800_000, "Gideon was threshing wheat in a winepress to hide it.")],
        source="t",
        published=True,
    )
    return recording.pk


class OffTests(TestCase):
    def test_everything_is_a_404_while_off(self) -> None:
        self.assertEqual(self.client.get("/ask/").status_code, 404)
        response = self.client.post(
            "/ask/query/", {"q": QUESTION}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 404)


@override_settings(**ON)
class PageTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def ask(self, body: dict[str, str]) -> tuple[int, dict[str, object], str]:
        response = self.client.post(
            "/ask/query/", body, content_type="application/json"
        )
        return response.status_code, response.json(), response["Cache-Control"]

    def test_the_page_is_the_same_for_everyone_and_cacheable(self) -> None:
        visitor = self.client.get("/ask/")
        self.client.force_login(make_learner())
        learner = self.client.get("/ask/")
        self.assertEqual(visitor.status_code, 200)
        self.assertEqual(visitor.content, learner.content)
        self.assertIn("s-maxage", visitor["Cache-Control"])
        self.assertContains(visitor, "data-ask")
        self.assertNotContains(visitor, "challenges.cloudflare.com")

    def test_a_question_gets_an_answer_never_cached(self) -> None:
        recording_id = seed()
        status, data, cache_control = self.ask({"q": QUESTION})
        self.assertEqual(status, 200)
        self.assertIn("no-store", cache_control)
        self.assertEqual(data["kind"], "answer")
        self.assertEqual(
            data["listen"][0]["url"],  # type: ignore[index]
            f"/tanach-study/perakim/shofetim/6/?t=760&r={recording_id}",
        )
        self.assertEqual(data["listen"][0]["at"], "12:40")  # type: ignore[index]

    def test_no_match(self) -> None:
        seed()
        status, data, _ = self.ask({"q": "What blessing do we say on thunder?"})
        self.assertEqual((status, data["kind"]), (200, "no_match"))

    def test_another_site_cannot_post(self) -> None:
        response = self.client.post(
            "/ask/query/",
            {"q": QUESTION},
            content_type="application/json",
            HTTP_ORIGIN="https://evil.example",
        )
        self.assertEqual(response.status_code, 403)
        form = self.client.post("/ask/query/", {"q": QUESTION})
        self.assertEqual(form.status_code, 403)

    def test_rate_limited(self) -> None:
        with override_settings(ASK_RATE_LIMIT_PER_HOUR=1):
            self.assertEqual(self.ask({"q": "first question"})[0], 200)
            status, data, cache_control = self.ask({"q": "second question"})
        self.assertEqual((status, data["error"]), (429, "rate_limited"))
        self.assertIn("no-store", cache_control)

    def test_report_an_answer(self) -> None:
        seed()
        _, data, _ = self.ask({"q": QUESTION})
        response = self.client.post(
            "/ask/report/", {"answer": data["answer"]}, content_type="application/json"
        )
        self.assertEqual(response.json(), {"reported": True})
        forged = self.client.post(
            "/ask/report/", {"answer": "1"}, content_type="application/json"
        )
        self.assertEqual(forged.status_code, 400)

    def test_captcha_on_the_ask_box_when_switched_on(self) -> None:
        keys = {"TURNSTILE_SITE_KEY": "site", "TURNSTILE_SECRET_KEY": "secret"}
        with (
            override_settings(ASK_QUERY_CAPTCHA=True, **keys),
            mock.patch(
                "tssite.core.captcha.TurnstileVerifier.verify", return_value=False
            ),
        ):
            self.assertContains(self.client.get("/ask/"), "challenges.cloudflare.com")
            self.assertEqual(self.ask({"q": QUESTION, "captcha": "x"})[0], 403)


@override_settings(**ON, **GOOGLE_ON)
class AskTeacherTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.learner = make_learner()

    def no_match_token(self) -> str:
        data = self.client.post(
            "/ask/query/",
            {"q": "What blessing on thunder?"},
            content_type="application/json",
        ).json()
        token: str = data["question"]
        return token

    def test_signed_in_learner_forwards_a_question(self) -> None:
        token = self.no_match_token()
        self.client.force_login(self.learner)
        response = self.client.post(
            "/accounts/ask/teacher/",
            {"question": token},
            content_type="application/json",
        )
        self.assertEqual(response.json(), {"forwarded": True})
        item = TeacherQuestion.objects.get()
        self.assertEqual(item.status, "open")
        self.assertEqual(item.question.user, self.learner)
        self.assertEqual(item.question.answer_status, "forwarded")
        again = self.client.post(
            "/accounts/ask/teacher/",
            {"question": token},
            content_type="application/json",
        )
        self.assertEqual(again.status_code, 400)

    def test_visitors_and_forged_tokens_are_refused(self) -> None:
        token = self.no_match_token()
        visitor = self.client.post(
            "/accounts/ask/teacher/",
            {"question": token},
            content_type="application/json",
        )
        self.assertEqual(visitor.status_code, 401)
        self.client.force_login(self.learner)
        forged = self.client.post(
            "/accounts/ask/teacher/",
            {"question": signing.dumps(1, salt="other")},
            content_type="application/json",
        )
        self.assertEqual(forged.status_code, 400)

    def test_the_teacher_form_needs_the_captcha_once_keys_are_set(self) -> None:
        token = self.no_match_token()
        self.client.force_login(self.learner)
        keys = {"TURNSTILE_SITE_KEY": "site", "TURNSTILE_SECRET_KEY": "secret"}
        with (
            override_settings(**keys),
            mock.patch(
                "tssite.core.captcha.TurnstileVerifier.verify", return_value=False
            ),
        ):
            response = self.client.post(
                "/accounts/ask/teacher/",
                {"question": token},
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 403)


class CaptchaTests(TestCase):
    def test_off_without_keys(self) -> None:
        self.assertTrue(captcha_ok("", "1.2.3.4"))


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class TeacherAnswerEmailTests(TestCase):
    def answered(self) -> TeacherQuestion:
        learner = make_learner()
        EmailAddress.objects.create(
            user=learner, email=learner.email, verified=True, primary=True
        )
        recording = make_recording(section="shofetim", unit="6")
        question = Question.objects.create(
            user=learner, text="Why a winepress?", normalized_hash="h"
        )
        return TeacherQuestion.objects.create(
            question=question,
            status="answered",
            answer_recording=recording,
            answer_start_ms=125_000,
        )

    def test_the_learner_is_emailed_once_with_the_minute(self) -> None:
        item = self.answered()
        friday_morning = datetime.datetime(2026, 12, 11, 14, tzinfo=datetime.UTC)
        report = send_teacher_answers(friday_morning)
        self.assertEqual(report.sent, [item.pk])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("?t=125&r=", mail.outbox[0].body)
        self.assertIn("at 2:05", mail.outbox[0].body)
        self.assertEqual(send_teacher_answers(friday_morning).sent, [])

    def test_nothing_on_shabbat_or_late_erev_shabbat(self) -> None:
        self.answered()
        shabbat = datetime.datetime(2026, 12, 12, 17, tzinfo=datetime.UTC)
        friday_evening = datetime.datetime(2026, 12, 11, 22, tzinfo=datetime.UTC)
        self.assertEqual(len(send_teacher_answers(shabbat).waiting), 1)
        self.assertEqual(len(send_teacher_answers(friday_evening).waiting), 1)
        self.assertEqual(mail.outbox, [])
        self.assertTrue(quiet_time(shabbat))


class WhatsAppReplyTests(TestCase):
    def test_reply_carries_the_listen_link(self) -> None:
        result = AskResult(
            kind="answer",
            question_id=1,
            body="He hid the wheat.",
            label="Summary of our classes.",
            listen=[
                Listen(
                    5, "Shofetim 6", "R. Joey Mizrachi", 760_000, "/p/?t=760&r=5", ""
                )
            ],
        )
        text = whatsapp_reply(result)
        self.assertIn("He hid the wheat.", text)
        self.assertIn("Listen: R. Joey Mizrachi, Shofetim 6, 12:40", text)
        self.assertIn("https://www.tanachstudy.com/p/?t=760&r=5", text)
        self.assertIn(
            "No class answers this yet", whatsapp_reply(AskResult("no_match", 2))
        )
