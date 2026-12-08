"""Spec 62 (Track D, N16): the 'What did I learn' recap and flashcards after
marking a perek learned, and review a week and a month later (S27). Only
published recaps and cards show (C-15); nothing prompts on שבת or יום טוב."""

import datetime
import io
import json
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase, override_settings

from tssite.content.api import Flashcard, PerekSummary, Recap, Status
from tssite.library.api import Unit
from tssite.media.api import Recording
from tssite.progress.api import (
    ReviewItem,
    ReviewResult,
    answer_review,
    is_rest_day,
    next_learning_day,
    review_dates,
    schedule_review,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
ON = override_settings(REVIEW_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)
PEREK = "/tanach-study/perakim/shofetim/6/"


def at(year: int, month: int, day: int) -> "mock._patch[mock.MagicMock]":
    moment = datetime.datetime(year, month, day, 16, tzinfo=datetime.UTC)
    return mock.patch("web.views.today._now", return_value=moment)


def shofetim(perek: str = "6") -> Unit:
    recording = make_recording(section="shofetim", section_title="Shofetim", unit=perek)
    return recording.part.unit


def cards(unit: Unit, n: int = 3, status: str = Status.PUBLISHED) -> None:
    for i in range(n):
        Flashcard.objects.create(
            unit=unit,
            front=f"Card {i} on {unit.slug}?",
            back=f"Answer {i}",
            status=status,
        )


class ScheduleTests(TestCase):
    def setUp(self) -> None:
        self.user = make_learner("dina")
        self.unit = shofetim()

    def test_a_week_and_a_month_on_local_dates_off_rest_days(self) -> None:
        self.assertEqual(review_dates(D(2026, 12, 7)), (D(2026, 12, 14), D(2027, 1, 6)))
        # Learned on a Saturday night's local Sunday... and a +7 that is שבת
        self.assertEqual(review_dates(D(2026, 12, 5))[0], D(2026, 12, 13))
        self.assertEqual(next_learning_day(D(2026, 12, 12)), D(2026, 12, 13))
        pesach = next_learning_day(D(2027, 4, 22))
        self.assertGreater(pesach, D(2027, 4, 22))
        self.assertFalse(is_rest_day(pesach))

    def test_good_then_good_finishes_and_again_is_two_days(self) -> None:
        schedule_review(self.user, self.unit.pk, D(2026, 12, 7))
        first = ReviewItem.objects.get()
        self.assertEqual((first.due_on, first.interval_days), (D(2026, 12, 14), 7))
        item = answer_review(
            self.user, self.unit.pk, ReviewResult.AGAIN, D(2026, 12, 14)
        )
        assert item is not None
        self.assertEqual(item.due_on, D(2026, 12, 16))
        self.assertEqual(item.reps, 0)
        item = answer_review(
            self.user, self.unit.pk, ReviewResult.GOOD, D(2026, 12, 16)
        )
        assert item is not None
        self.assertEqual((item.due_on, item.interval_days), (D(2027, 1, 6), 30))
        item = answer_review(self.user, self.unit.pk, ReviewResult.GOOD, D(2027, 1, 6))
        assert item is not None
        self.assertIsNone(item.due_on)
        self.assertEqual(item.reps, 2)
        # Thursday's "again" comes back on Sunday, not שבת
        item = answer_review(
            self.user, self.unit.pk, ReviewResult.AGAIN, D(2026, 12, 10)
        )
        assert item is not None
        self.assertEqual(item.due_on, D(2026, 12, 13))

    def test_a_late_first_review_is_not_due_in_the_past(self) -> None:
        schedule_review(self.user, self.unit.pk, D(2026, 12, 7))
        item = answer_review(self.user, self.unit.pk, ReviewResult.GOOD, D(2027, 2, 1))
        assert item is not None
        self.assertEqual(item.due_on, D(2027, 2, 2))

    def test_someone_elses_review_is_not_theirs(self) -> None:
        schedule_review(self.user, self.unit.pk, D(2026, 12, 7))
        other = make_learner("other")
        self.assertIsNone(
            answer_review(other, self.unit.pk, ReviewResult.GOOD, D(2026, 12, 14))
        )

    def test_old_code_can_insert_recaps_and_cards(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_recap (unit_id) VALUES (%s)", [self.unit.pk]
            )
            cursor.execute(
                "INSERT INTO tssite_flashcard (unit_id) VALUES (%s)", [self.unit.pk]
            )
        recap = Recap.objects.get()
        self.assertEqual(
            (recap.status, recap.language, recap.lines), (Status.DRAFT, "en", [])
        )
        self.assertEqual(Flashcard.objects.get().status, Status.DRAFT)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class OffTests(TestCase):
    def test_everything_is_off_by_default(self) -> None:
        unit = shofetim()
        Recap.objects.create(
            unit=unit, lines=["One.", "Two.", "Three."], status=Status.PUBLISHED
        )
        cards(unit)
        user = make_learner("dina")
        self.client.force_login(user)
        recording = Recording.objects.get(part__unit=unit)
        response = self.client.post(
            "/accounts/progress/learned/",
            json.dumps({"recording": recording.pk}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ReviewItem.objects.exists())
        self.assertEqual(self.client.get("/accounts/review/").status_code, 404)
        self.assertEqual(
            self.client.post(f"/accounts/review/{unit.pk}/").status_code, 404
        )
        self.assertNotContains(self.client.get(PEREK), "data-recap")
        self.assertNotContains(self.client.get("/accounts/today/"), "Quick review")


@ON
class PageTests(TestCase):
    def setUp(self) -> None:
        self.unit = shofetim()
        self.user = make_learner("dina")
        self.client.force_login(self.user)

    def post(self, path: str, body: object) -> tuple[int, dict[str, object]]:
        response = self.client.post(
            path, json.dumps(body), content_type="application/json"
        )
        return response.status_code, response.json()

    def test_marking_learned_schedules_the_reviews(self) -> None:
        recording = Recording.objects.get(part__unit=self.unit)
        today = datetime.datetime.now(datetime.UTC).date()
        status, _ = self.post(
            "/accounts/progress/learned/",
            {"recording": recording.pk, "day": today.isoformat()},
        )
        self.assertEqual(status, 200)
        item = ReviewItem.objects.get(user=self.user, unit=self.unit)
        self.assertEqual(item.learned_on, today)
        self.assertEqual(item.due_on, review_dates(today)[0])

    def test_the_perek_page_has_only_the_published_recap_and_cards_hidden(self) -> None:
        Recap.objects.create(
            unit=self.unit,
            lines=["Midian oppresses Israel.", "An angel finds Gideon.", "The fleece."],
            status=Status.PUBLISHED,
        )
        cards(self.unit)
        cards(self.unit, 1, Status.DRAFT)
        Flashcard.objects.filter(status=Status.DRAFT).update(front="[draft] secret")
        page = self.client.get(PEREK)
        self.assertContains(page, '<section class="recap" id="recap" data-recap hidden')
        self.assertContains(page, "The fleece.")
        self.assertContains(page, "Card 2 on 6?")
        self.assertNotContains(page, "[draft] secret")
        self.assertContains(page, "flashcards.js")

    def test_a_draft_recap_never_shows(self) -> None:
        Recap.objects.create(unit=self.unit, lines=["[draft] x"], status=Status.DRAFT)
        self.assertNotContains(self.client.get(PEREK), "data-recap")

    def test_today_card_on_a_weekday_never_on_shabbat_at_most_five(self) -> None:
        cards(self.unit)
        seven = shofetim("7")
        cards(seven)
        ReviewItem.objects.create(
            user=self.user, unit=self.unit, due_on=D(2026, 12, 14)
        )
        ReviewItem.objects.create(user=self.user, unit=seven, due_on=D(2026, 12, 14))
        with at(2026, 12, 14):
            page = self.client.get("/accounts/today/")
        self.assertContains(page, "Quick review: 3 cards from Shofetim 6")
        self.assertNotContains(page, "Shofetim 7")
        with at(2026, 12, 19):  # שבת
            self.assertNotContains(self.client.get("/accounts/today/"), "Quick review")
        with at(2026, 12, 10):  # not due yet
            self.assertNotContains(self.client.get("/accounts/today/"), "Quick review")

    def test_no_card_without_published_cards(self) -> None:
        cards(self.unit, 3, Status.DRAFT)
        ReviewItem.objects.create(
            user=self.user, unit=self.unit, due_on=D(2026, 12, 14)
        )
        with at(2026, 12, 14):
            self.assertNotContains(self.client.get("/accounts/today/"), "Quick review")

    def test_the_review_page_and_answers(self) -> None:
        cards(self.unit)
        Flashcard.objects.filter(front="Card 0 on 6?").update(
            recording=Recording.objects.get(part__unit=self.unit), at_ms=760_000
        )
        week_ago = datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(
            days=7
        )
        ReviewItem.objects.create(
            user=self.user, unit=self.unit, learned_on=week_ago, due_on=week_ago
        )
        page = self.client.get("/accounts/review/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page.get("Cache-Control", ""))
        self.assertContains(page, f'data-review="{self.unit.pk}"')
        self.assertContains(page, "Card 1 on 6?")
        self.assertContains(page, "Listen from 12:40")
        self.assertContains(page, "?recording=")
        self.assertContains(page, "&amp;at=760#listen")
        self.assertNotContains(page, "score:")
        thursday = datetime.datetime(2026, 12, 10, 16, tzinfo=datetime.UTC)
        with mock.patch("web.views.review._now", return_value=thursday):
            status, body = self.post(
                f"/accounts/review/{self.unit.pk}/",
                {"result": "again", "day": "2026-12-10"},
            )
        self.assertEqual(status, 200)
        self.assertEqual(body["message"], "It will come back on Sunday.")
        status, body = self.post(
            f"/accounts/review/{self.unit.pk}/", {"result": "good"}
        )
        self.assertEqual((status, body["message"]), (200, "See you in about a month."))

    def test_bad_answers(self) -> None:
        self.assertEqual(
            self.post(f"/accounts/review/{self.unit.pk}/", {"result": "good"})[0], 404
        )
        ReviewItem.objects.create(
            user=self.user, unit=self.unit, due_on=D(2026, 12, 14)
        )
        self.assertEqual(
            self.post(f"/accounts/review/{self.unit.pk}/", {"result": "meh"})[0], 400
        )
        self.assertEqual(
            self.post(
                f"/accounts/review/{self.unit.pk}/", {"result": "good", "score": 3}
            )[0],
            400,
        )
        self.client.logout()
        self.assertEqual(
            self.post(f"/accounts/review/{self.unit.pk}/", {"result": "good"})[0], 401
        )
        self.assertEqual(self.client.get("/accounts/review/").status_code, 302)


class DraftingTests(TestCase):
    def setUp(self) -> None:
        self.unit = shofetim()
        PerekSummary.objects.create(
            unit=self.unit,
            language="en",
            body="Midian oppresses Israel. An angel finds Gideon. Gideon asks for a sign.",
            status=Status.PUBLISHED,
        )

    def test_without_a_provider_the_command_refuses(self) -> None:
        with self.assertRaises(CommandError):
            call_command("draft_recaps", "shofetim", stdout=io.StringIO())

    @override_settings(AI_DRAFTING_PROVIDER="fake", REVIEW_ENABLED=True)
    def test_the_fake_drafts_a_recap_and_three_cards_that_never_show(self) -> None:
        out = io.StringIO()
        call_command("draft_recaps", "shofetim", "6", stdout=out)
        self.assertIn("shofetim 6: 4 draft(s)", out.getvalue())
        recap = Recap.objects.get()
        self.assertEqual(recap.status, Status.DRAFT)
        self.assertTrue(recap.ai_drafted)
        self.assertEqual(len(recap.lines), 3)
        self.assertEqual(
            Flashcard.objects.filter(status=Status.DRAFT, ai_drafted=True).count(), 3
        )
        self.assertNotContains(self.client.get(PEREK), "data-recap")
        # A second run leaves the recap alone and adds only cards
        call_command("draft_recaps", "shofetim", "6", stdout=io.StringIO())
        self.assertEqual(Recap.objects.count(), 1)

    @override_settings(AI_DRAFTING_PROVIDER="fake")
    def test_dry_run(self) -> None:
        out = io.StringIO()
        call_command("draft_recaps", "shofetim", "--dry-run", stdout=out)
        self.assertIn("[dry run]", out.getvalue())
        self.assertFalse(Recap.objects.exists())
        self.assertFalse(Flashcard.objects.exists())
