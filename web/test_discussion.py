"""Spec 64 (Track D, N15): discussion and שבת-table questions on a perek, in the
Friday email and on the week's printout; AI drafts through the provider
interface (D-18) and only reviewed, published ones ever shown (C-15)."""

import datetime
import io

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase, override_settings

from tssite.content.api import (
    DiscussionPrompt,
    DraftRequest,
    FakeProvider,
    PerekSummary,
    Status,
    table_questions,
)
from tssite.library.api import Unit
from tssite.progress.api import LearnerSettings
from tssite.reminders.api import send_due_reminders
from tssite.schedules.api import Schedule, week_for
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
ON = override_settings(DISCUSSION_ENABLED=True, **CDN_STORAGE)
PEREK = "/tanach-study/perakim/shofetim/6/"


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


def prompt(unit: Unit | None = None, **fields: object) -> DiscussionPrompt:
    values: dict[str, object] = {
        "status": Status.PUBLISHED,
        "text_en": "Why a winepress?",
    }
    values.update(fields)
    return DiscussionPrompt.objects.create(unit=unit, **values)


class ModelTests(TestCase):
    def test_old_code_can_insert_with_no_columns_but_the_id(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO tssite_discussionprompt DEFAULT VALUES")
        row = DiscussionPrompt.objects.get()
        self.assertEqual(row.status, Status.DRAFT)
        self.assertEqual((row.kind, row.audience), ("discussion", "adult"))
        self.assertFalse(row.ai_drafted)
        self.assertIsNotNone(row.created_at)

    def test_deleting_the_writer_keeps_the_question(self) -> None:
        writer = make_learner("staff")
        prompt(created_by=writer, reviewed_by=writer)
        writer.delete()
        row = DiscussionPrompt.objects.get()
        self.assertIsNone(row.created_by)
        self.assertIsNone(row.reviewed_by)


class PerekPageTests(TestCase):
    def setUp(self) -> None:
        self.unit = make_recording(section="shofetim", unit="6").part.unit

    def test_off_by_default_even_when_published(self) -> None:
        prompt(self.unit)
        page = self.client.get(PEREK)
        self.assertNotContains(page, 'id="discuss"')
        self.assertNotContains(page, "Why a winepress?")

    @ON
    def test_published_questions_show_and_drafts_never_do(self) -> None:
        prompt(self.unit)
        prompt(self.unit, kind="modern", text_en="Where do we hide today?")
        prompt(self.unit, status=Status.DRAFT, text_en="[draft] secret")
        prompt(
            self.unit,
            kind="shabbat_table",
            audience="family",
            text_en="Where was Gideon threshing?",
            answer_en="In a winepress",
            text_he="איפה גדעון חבט חטים?",
        )
        page = self.client.get(PEREK)
        self.assertContains(page, 'href="#discuss"')
        self.assertContains(page, "Why a winepress?")
        self.assertContains(page, "Where do we hide today?")
        self.assertNotContains(page, "[draft] secret")
        self.assertContains(page, "<summary>Show answer</summary>")
        self.assertContains(page, '<p lang="he" dir="rtl">איפה גדעון חבט חטים?</p>')
        text = page.content.decode()
        # modern relevance comes after the plain discussion questions
        self.assertLess(text.index("Why a winepress?"), text.index("Where do we hide"))

    @ON
    def test_no_tab_without_published_questions(self) -> None:
        prompt(self.unit, status=Status.DRAFT)
        self.assertNotContains(self.client.get(PEREK), 'href="#discuss"')


class TableQuestionTests(TestCase):
    def test_parasha_first_then_perakim_at_most_four(self) -> None:
        unit = make_recording(section="shofetim", unit="6").part.unit
        for n in range(3):
            prompt(unit, kind="shabbat_table", text_en=f"perek {n}")
        for n in range(3):
            prompt(parasha_slug="miketz", kind="shabbat_table", text_en=f"parasha {n}")
        prompt(parasha_slug="miketz", kind="discussion", text_en="adults only")
        found = [q.text_en for q in table_questions(["miketz"], [unit.pk])]
        self.assertEqual(found, ["parasha 0", "parasha 1", "parasha 2", "perek 0"])


@override_settings(
    REMINDER_SITE_URL="https://www.example.com",
    REMINDER_FROM_EMAIL="Tanach Study <reminders@example.com>",
    REMINDER_SENDER="django",
    DISCUSSION_ENABLED=True,
    **CDN_STORAGE,
)
class FridayEmailTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [make_recording(unit=str(n)) for n in range(1, 11)]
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
        Schedule.objects.create(
            owner=user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )
        week = week_for(D(2026, 12, 12))
        assert week is not None
        assert week.parashot
        self.parasha = week.parashot[0][1]

    def body(self, when: datetime.datetime) -> tuple[str, str]:
        mail.outbox.clear()
        send_due_reminders(when)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        assert isinstance(message, EmailMultiAlternatives)
        return str(message.body), str(message.alternatives[0][0])

    def test_friday_has_the_published_family_questions(self) -> None:
        prompt(
            parasha_slug=self.parasha,
            kind="shabbat_table",
            text_en="Why did Yosef hide who he was?",
            answer_en="To see if his brothers had changed",
        )
        prompt(
            parasha_slug=self.parasha,
            kind="shabbat_table",
            status=Status.DRAFT,
            text_en="draft q",
        )
        text, html = self.body(utc(2026, 12, 11, 12, 5))  # Friday 7:05 AM in New York
        self.assertIn("For the Shabbat table:", text)
        self.assertIn("1. Why did Yosef hide who he was?", text)
        self.assertIn("To see if his brothers had changed", text)
        self.assertNotIn("draft q", text)
        self.assertIn("For the Shabbat table", html)

    def test_not_on_a_weekday_and_not_while_off(self) -> None:
        prompt(parasha_slug=self.parasha, kind="shabbat_table", text_en="Q?")
        text, _ = self.body(utc(2026, 12, 10, 12, 5))  # Thursday
        self.assertNotIn("Shabbat table", text)
        with override_settings(DISCUSSION_ENABLED=False):
            text, _ = self.body(utc(2026, 12, 11, 12, 5))
        self.assertNotIn("Shabbat table", text)

    def test_nothing_is_sent_on_shabbat_itself(self) -> None:
        prompt(parasha_slug=self.parasha, kind="shabbat_table", text_en="Q?")
        send_due_reminders(utc(2026, 12, 12, 12, 5))
        self.assertEqual(mail.outbox, [])


@override_settings(
    PRINT_CENTER_ENABLED=True, DISCUSSION_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE
)
class PrintTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n), audio=f"y/{n}.mp3")
        Schedule.objects.create(
            owner=None,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
            is_featured=True,
            slug="nach-test",
        )

    def week(self) -> str:
        return self.client.get(
            "/print/week/?schedule=nach-test&week=2026-12-09"
        ).content.decode()

    def test_the_last_page_has_the_questions_and_the_answers_upside_down(self) -> None:
        unit = Unit.objects.get(book__slug="yehoshua", slug="2")
        prompt(
            unit,
            kind="shabbat_table",
            text_en="Who hid the spies?",
            answer_en="Rachav, and God saved her",
        )
        page = self.week()
        self.assertIn("table-sheet", page)
        self.assertIn("Who hid the spies?", page)
        self.assertIn('class="upside-down"', page)
        self.assertIn("G-d saved her", page)  # print_safe
        self.assertNotIn("God saved", page)

    def test_no_page_without_published_questions(self) -> None:
        self.assertNotIn("table-sheet", self.week())


class DraftingTests(TestCase):
    def setUp(self) -> None:
        self.unit = make_recording(section="shofetim", unit="6").part.unit
        PerekSummary.objects.create(
            unit=self.unit,
            language="en",
            body="Midian oppresses Israel. An angel finds Gideon threshing in a winepress.",
            status=Status.PUBLISHED,
        )

    def test_without_a_provider_the_command_refuses(self) -> None:
        with self.assertRaises(CommandError) as raised:
            call_command("draft_prompts", "shofetim", stdout=io.StringIO())
        self.assertIn("D-18", str(raised.exception))

    @override_settings(AI_DRAFTING_PROVIDER="fake", DISCUSSION_ENABLED=True)
    def test_the_fake_drafts_only_drafts_that_never_show(self) -> None:
        out = io.StringIO()
        call_command("draft_prompts", "shofetim", "6", stdout=out)
        self.assertIn("shofetim 6: 6 draft(s)", out.getvalue())
        rows = DiscussionPrompt.objects.all()
        self.assertEqual(rows.count(), 6)
        self.assertTrue(all(r.status == Status.DRAFT and r.ai_drafted for r in rows))
        self.assertTrue(all("needs a person's review" in r.source_note for r in rows))
        self.assertEqual(
            rows.filter(kind="shabbat_table").exclude(answer_en="").count(), 3
        )
        self.assertNotContains(self.client.get(PEREK), "[draft]")

    @override_settings(AI_DRAFTING_PROVIDER="fake")
    def test_dry_run_and_no_summary(self) -> None:
        out = io.StringIO()
        call_command("draft_prompts", "shofetim", "--dry-run", stdout=out)
        self.assertIn("[dry run]", out.getvalue())
        self.assertEqual(DiscussionPrompt.objects.count(), 0)
        PerekSummary.objects.all().delete()
        out = io.StringIO()
        call_command("draft_prompts", "shofetim", stdout=out)
        self.assertIn("no published summary of our own", out.getvalue())

    def test_the_fake_never_leaves_the_box(self) -> None:
        items = FakeProvider().draft(DraftRequest("recap", "Shofetim 6", "One. Two."))
        self.assertEqual(len(items), 3)
        self.assertTrue(all(i.text.startswith("[draft]") for i in items))


class AdminTests(TestCase):
    def test_publishing_is_the_review_and_stamps_the_reviewer(self) -> None:
        staff = User.objects.create_superuser("staff", "s@example.com", "x")
        self.client.force_login(staff)
        row = prompt(status=Status.DRAFT, ai_drafted=True)
        response = self.client.post(
            "/admin/tssite/discussionprompt/",
            {"action": "review_and_publish", "_selected_action": [row.pk]},
        )
        self.assertEqual(response.status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.status, Status.PUBLISHED)
        self.assertEqual(row.reviewed_by, staff)
        self.assertIsNotNone(row.reviewed_at)
        self.assertEqual(
            self.client.get("/admin/tssite/discussionprompt/").status_code, 200
        )
        self.assertEqual(
            self.client.get(
                f"/admin/tssite/discussionprompt/{row.pk}/change/"
            ).status_code,
            200,
        )
