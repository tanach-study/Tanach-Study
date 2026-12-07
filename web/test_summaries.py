"""Spec 17: summaries on the perek page, Today and the email; the daily post."""

import csv
import datetime
import io
from unittest import mock

from allauth.account.models import EmailAddress
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.content.api import (
    HAR_ETZION,
    DailyPost,
    PerekSummary,
    Status,
    excerpt,
    post_for,
    summaries_for_perek,
    whatsapp_text,
)
from tssite.progress.api import LearnerSettings
from tssite.reminders.api import send_due_reminders
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
FULL = (
    "Yehoshua sends two spies to Yericho. Rachav hides them on the roof. "
    "She asks for a promise of safety for her family."
)


def unit_of(n: int) -> int:
    from tssite.library.api import Unit

    return Unit.objects.get(book__slug="yehoshua", slug=str(n)).pk


@override_settings(**CDN_STORAGE)
class PageTests(TestCase):
    def setUp(self) -> None:
        make_recording(unit="2", audio="a/2.mp3")
        self.unit = unit_of(2)

    def summary(self, **fields: object) -> PerekSummary:
        values: dict[str, object] = {
            "unit_id": self.unit,
            "language": "en",
            "body": FULL,
            "source_name": "Tanach Study",
            "status": Status.PUBLISHED,
        }
        return PerekSummary.objects.create(**{**values, **fields})

    def page(self) -> str:
        return self.client.get("/tanach-study/perakim/yehoshua/2/").content.decode()

    def test_a_published_summary_is_before_the_audio_and_credited(self) -> None:
        self.summary(source_url="https://example.org/s")
        html = self.page()
        self.assertIn(FULL, html)
        self.assertIn("From Tanach Study", html)
        self.assertLess(html.index("data-summary"), html.index("<audio"))

    def test_a_draft_never_shows(self) -> None:
        self.summary(status=Status.DRAFT)
        self.assertNotIn(FULL, self.page())
        self.assertEqual(summaries_for_perek("yehoshua", "2"), [])

    def test_hebrew_is_right_to_left_and_english_comes_first(self) -> None:
        self.summary(language="he", body="יהושע שולח שני מרגלים.")
        self.summary()
        html = self.page()
        self.assertIn('lang="he" dir="rtl" data-summary', html)
        self.assertLess(html.index(FULL), html.index("יהושע שולח"))

    def test_har_etzion_is_an_excerpt_and_a_link_until_permission(self) -> None:
        self.summary(source_name=HAR_ETZION)
        html = self.page()
        self.assertIn("Yehoshua sends two spies to Yericho.", html)
        self.assertNotIn("Rachav hides them", html)
        self.assertIn("שניים ליום, Yeshivat Har Etzion", html)
        self.assertIn('href="https://www.etzion.org.il"', html)
        self.assertIn("Read the full summary", html)

    @override_settings(SHNAYIM_FULL_TEXT=True)
    def test_with_permission_the_full_text_shows(self) -> None:
        self.summary(source_name=HAR_ETZION)
        self.assertIn("Rachav hides them", self.page())

    def test_our_own_summary_wins_over_the_excerpt(self) -> None:
        self.summary(source_name=HAR_ETZION)
        self.summary(body="Our own words about the spies.")
        html = self.page()
        self.assertIn("Our own words", html)
        self.assertNotIn("Yeshivat Har Etzion", html)

    def test_a_text_only_perek_has_no_summary_block(self) -> None:
        self.assertNotIn(
            "data-summary",
            self.client.get("/tanach-study/perakim/yehoshua/3/").content.decode(),
        )


class ExcerptTests(SimpleTestCase):
    def test_the_first_sentence_and_a_cap(self) -> None:
        self.assertEqual(excerpt("One. Two."), "One.")
        long = "word " * 100
        self.assertTrue(excerpt(long).endswith("…"))
        self.assertLessEqual(len(excerpt(long)), 200)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class TodayTests(TestCase):
    def test_the_post_and_the_summary_come_before_the_audio(self) -> None:
        make_recording(unit="1", audio="a/1.mp3")
        learner = make_learner()
        schedule = Schedule.objects.create(
            owner=learner,
            name="Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )
        PerekSummary.objects.create(
            unit_id=unit_of(1), body="Summary of perek one.", status=Status.PUBLISHED
        )
        PerekSummary.objects.create(
            unit_id=unit_of(1),
            body="Draft summary.",
            source_name="Other",
            status=Status.DRAFT,
        )
        DailyPost.objects.create(
            schedule=schedule,
            day=D(2026, 12, 6),
            title="Sunday",
            body_en="Tonight's post.",
            status=Status.PUBLISHED,
        )
        self.client.force_login(learner)
        moment = datetime.datetime(2026, 12, 6, 15, tzinfo=datetime.UTC)
        with mock.patch("web.views.today._now", return_value=moment):
            html = self.client.get("/accounts/today/").content.decode()
        self.assertIn("Tonight&#x27;s post.", html)
        self.assertIn("Summary of perek one.", html)
        self.assertNotIn("Draft summary.", html)
        self.assertLess(html.index("Summary of perek one."), html.index("<audio"))
        self.assertLess(
            html.index("Tonight&#x27;s post."), html.index("Summary of perek one.")
        )


@override_settings(
    REMINDER_SITE_URL="https://www.example.com",
    REMINDER_SENDER="django",
    **CDN_STORAGE,
)
class EmailTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 4):
            make_recording(unit=str(n))
        user = make_learner("dina")
        EmailAddress.objects.create(
            user=user, email=user.email, verified=True, primary=True
        )
        LearnerSettings.objects.create(
            user=user,
            timezone="America/New_York",
            reminder_enabled=True,
            reminder_time=datetime.time(7, 0),
        )
        self.schedule = Schedule.objects.create(
            owner=user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )

    def send(self) -> str:
        moment = datetime.datetime(
            2026, 12, 8, 12, 5, tzinfo=datetime.UTC
        )  # Tue 7:05 NY
        send_due_reminders(moment)
        self.assertEqual(len(mail.outbox), 1)
        return str(mail.outbox[0].body)

    def test_the_published_post_is_in_the_email(self) -> None:
        DailyPost.objects.create(
            schedule=self.schedule,
            day=D(2026, 12, 8),
            title="Tuesday",
            body_en="Read the summary first.",
            body_he="קראו את התקציר.",
            status=Status.PUBLISHED,
        )
        body = self.send()
        self.assertIn("Read the summary first.", body)
        self.assertIn("קראו את התקציר.", body)
        message = mail.outbox[0]
        assert isinstance(message, EmailMultiAlternatives)
        html = str(message.alternatives[0][0])
        self.assertIn("Read the summary first.", html)

    def test_an_unpublished_post_is_skipped(self) -> None:
        DailyPost.objects.create(
            schedule=self.schedule,
            day=D(2026, 12, 8),
            body_en="Secret draft.",
            status=Status.DRAFT,
        )
        self.assertNotIn("Secret draft.", self.send())
        self.assertIsNone(post_for(self.schedule.id, D(2026, 12, 8)))


@override_settings(**CDN_STORAGE)
class ImportTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 21):
            make_recording(unit=str(n))

    def rows(self, extra: list[list[str]] | None = None) -> str:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["date", "sefer", "perek", "language", "text", "source"])
        for n in range(1, 21):
            writer.writerow(
                [
                    f"2026-11-{n:02d}",
                    "yehoshua",
                    str(n),
                    "en",
                    f"Summary {n}.",
                    "Har Etzion",
                ]
            )
        writer.writerows(extra or [])
        return out.getvalue()

    def run_import(self, text: str, *args: str) -> tuple[str, str]:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "s.csv"
            path.write_text(text, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            call_command("import_summaries", str(path), *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_twenty_rows_idempotent_and_unmapped_reported(self) -> None:
        text = self.rows(
            [
                ["2026-11-21", "yehoshua", "99", "en", "No such perek.", ""],
                ["2026-11-22", "yehoshua", "1", "fr", "Mauvaise langue.", ""],
                ["soon", "yehoshua", "1", "en", "Bad date.", ""],
            ]
        )
        out, err = self.run_import(text)
        self.assertIn("created 20", out)
        self.assertIn("could not map 3", out)
        self.assertIn("row 22: no perek yehoshua 99", err)
        self.assertEqual(PerekSummary.objects.count(), 20)
        self.assertEqual(
            PerekSummary.objects.filter(
                source_name=HAR_ETZION, status=Status.DRAFT
            ).count(),
            20,
        )
        out, _ = self.run_import(text)
        self.assertIn("created 0; updated 0; unchanged 20", out)
        self.assertEqual(PerekSummary.objects.count(), 20)

    def test_a_published_summary_is_never_overwritten(self) -> None:
        self.run_import(self.rows(), "--publish")
        PerekSummary.objects.filter(unit_id=unit_of(1)).update(body="Edited by Jesse.")
        out, _ = self.run_import(self.rows())
        self.assertIn("kept published 20", out)
        self.assertEqual(
            PerekSummary.objects.get(unit_id=unit_of(1)).body, "Edited by Jesse."
        )

    def test_a_wrong_header_is_an_error(self) -> None:
        from django.core.management.base import CommandError

        with self.assertRaisesMessage(CommandError, "needs the columns"):
            self.run_import("a,b\n1,2\n")


class WhatsAppTests(SimpleTestCase):
    def test_bold_title_hebrew_marks_and_links(self) -> None:
        text = whatsapp_text(
            "Yehoshua 2",
            "Today we read about רחב in the city.\nSecond line.",
            "רחב מסתירה את המרגלים.",
            [
                (
                    "Yehoshua 2",
                    "https://www.example.com/tanach-study/perakim/yehoshua/2/",
                )
            ],
        )
        self.assertTrue(text.startswith("*Yehoshua 2*\n\n"))
        self.assertIn("\u200fרחב\u200f", text)
        self.assertIn(
            "\nרחב מסתירה את המרגלים.\n", text
        )  # an all-Hebrew line is left alone
        self.assertNotIn("\u200fרחב מסתירה", text)
        self.assertIn("Yehoshua 2: https://www.example.com/", text)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class AdminTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n), audio=f"a/{n}.mp3")
        staff = make_learner("staff", is_staff=True, is_superuser=True)
        self.client.force_login(staff)
        self.schedule = Schedule.objects.create(
            owner=None,
            name="Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
            is_featured=True,
            slug="nach-test",
        )
        PerekSummary.objects.create(
            unit_id=unit_of(1), body="Draft words about perek one.", status=Status.DRAFT
        )

    def test_the_new_post_is_prefilled_with_the_days_perakim(self) -> None:
        with mock.patch(
            "tssite.admin.timezone.now",
            return_value=datetime.datetime(2026, 12, 6, 15, tzinfo=datetime.UTC),
        ):
            html = self.client.get(
                f"/admin/tssite/dailypost/add/?schedule={self.schedule.pk}&day=2026-12-06"
            ).content.decode()
        self.assertIn("Yehoshua 1", html)
        self.assertIn("Draft words about perek one.", html)
        self.assertIn('dir="auto"', html)

    def test_next_learning_day_skips_shabbat(self) -> None:
        # Saturday Dec 12 in New York: the form jumps to Sunday the 13th
        moment = datetime.datetime(2026, 12, 12, 15, tzinfo=datetime.UTC)
        with mock.patch("tssite.admin.timezone.now", return_value=moment):
            html = self.client.get(
                f"/admin/tssite/dailypost/add/?schedule={self.schedule.pk}"
            ).content.decode()
        self.assertIn('name="day" value="2026-12-13"', html)

    def test_publish_whatsapp_copy_and_staff_only(self) -> None:
        post = DailyPost.objects.create(
            schedule=self.schedule, day=D(2026, 12, 6), title="Sunday", body_en="Hello."
        )
        self.client.post(
            "/admin/tssite/dailypost/",
            {"action": "publish_selected", "_selected_action": [post.pk]},
        )
        post.refresh_from_db()
        self.assertEqual(post.status, Status.PUBLISHED)
        self.assertIsNotNone(post.published_at)
        page = self.client.get(
            f"/admin/tssite/dailypost/{post.pk}/change/"
        ).content.decode()
        self.assertIn(f"/admin/tssite/dailypost/{post.pk}/whatsapp/", page)
        self.assertIn("New York", page)
        response = self.client.get(f"/admin/tssite/dailypost/{post.pk}/whatsapp/")
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertTrue(response.content.decode().startswith("*Sunday*"))
        self.assertIn("/tanach-study/perakim/yehoshua/1/", response.content.decode())
        self.client.logout()
        self.assertEqual(
            self.client.get(f"/admin/tssite/dailypost/{post.pk}/whatsapp/").status_code,
            302,
        )
        self.client.force_login(make_learner("reader"))
        self.assertEqual(
            self.client.get(f"/admin/tssite/dailypost/{post.pk}/whatsapp/").status_code,
            302,
        )
