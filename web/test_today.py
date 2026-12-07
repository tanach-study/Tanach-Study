"""Slice 04: the Today page."""

import datetime
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils.html import escape

from tssite.progress.api import mark_learned, save_position
from tssite.schedules.api import Schedule, hebrew_date
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date


def at(
    year: int, month: int, day: int, hour: int = 12
) -> "mock._patch[mock.MagicMock]":
    """Set the Today page's clock (UTC)."""
    moment = datetime.datetime(year, month, day, hour, tzinfo=datetime.UTC)
    return mock.patch("web.views.today._now", return_value=moment)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class TodayTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [
            make_recording(unit=str(n), audio=f"archives/yehoshua-{n}.mp3")
            for n in range(1, 21)
        ]
        self.learner = make_learner()
        self.client.force_login(self.learner)

    def schedule(self, start: datetime.date, **fields: object) -> Schedule:
        return Schedule.objects.create(
            owner=self.learner,
            name="Nach",
            track="nach",
            start_date=start,
            timezone="America/New_York",
            **fields,
        )

    def test_it_is_private(self) -> None:
        self.client.logout()
        response = self.client.get("/accounts/today/")
        self.assertRedirects(
            response,
            "/accounts/login/?next=/accounts/today/",
            fetch_redirect_response=False,
        )
        self.client.force_login(self.learner)
        response = self.client.get("/accounts/today/")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["X-Robots-Tag"], "noindex")

    def test_accounts_root_goes_to_today(self) -> None:
        response = self.client.get("/accounts/")
        self.assertRedirects(
            response, "/accounts/today/", fetch_redirect_response=False
        )

    def test_without_a_schedule_it_offers_one(self) -> None:
        response = self.client.get("/accounts/today/")
        self.assertContains(response, "Choose a schedule")
        self.assertContains(response, 'href="/accounts/schedule/new/"')

    def test_todays_perek_ready_to_play(self) -> None:
        self.schedule(D(2026, 12, 6))  # Sunday
        with at(2026, 12, 8):  # Tuesday: the third perek
            response = self.client.get("/accounts/today/")
        third = self.recordings[2]
        self.assertContains(response, "Today&#x27;s perek")
        self.assertContains(response, "Yehoshua 3")
        self.assertContains(response, "יהושע ג׳")
        self.assertContains(
            response, f'data-recording-id="{third.pk}"></audio>', html=False
        )
        self.assertContains(response, "Mark learned")
        self.assertContains(response, "2 of 20 perakim")
        self.assertContains(response, escape(hebrew_date(D(2026, 12, 8))))

    def test_the_date_is_the_learners_own(self) -> None:
        self.schedule(D(2026, 12, 6))
        # 03:00 UTC Wednesday is still Tuesday evening in New York
        with at(2026, 12, 9, hour=3):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Yehoshua 3")
        self.assertContains(response, "Good evening")

    def test_two_a_day(self) -> None:
        self.schedule(D(2026, 12, 6), per_day=2)
        with at(2026, 12, 7):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Today&#x27;s 2 perakim")
        self.assertContains(response, "Yehoshua 3")
        self.assertContains(response, "Yehoshua 4")

    def test_shabbat(self) -> None:
        self.schedule(D(2026, 12, 6))
        with at(2026, 12, 12):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Shabbat Shalom")
        self.assertContains(response, "Next, Sun, Dec 13")
        self.assertContains(response, "Yehoshua 7")
        self.assertNotContains(response, "<audio")

    def test_yom_tov(self) -> None:
        self.schedule(D(2027, 4, 19))
        with at(2027, 4, 22):  # first day of Pesach
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Chag Sameach")
        self.assertContains(response, "פסח")

    def test_before_the_start_and_after_the_end(self) -> None:
        self.schedule(D(2026, 12, 13))
        with at(2026, 12, 8):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Your schedule is ready")
        self.assertContains(response, "Yehoshua 1")
        Schedule.objects.update(start_date=D(2026, 1, 1))
        with at(2026, 12, 8):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Mazal tov!")

    def test_learned_today_shows_on_the_card(self) -> None:
        self.schedule(D(2026, 12, 6))
        mark_learned(
            self.learner,
            self.recordings[2].pk,
            D(2026, 12, 8),
            datetime.datetime(2026, 12, 8, tzinfo=datetime.UTC),
        )
        with at(2026, 12, 8):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Learned 1×")

    def test_catch_up_lists_what_was_not_marked(self) -> None:
        self.schedule(D(2026, 12, 6))
        now = datetime.datetime(2026, 12, 9, tzinfo=datetime.UTC)
        mark_learned(self.learner, self.recordings[0].pk, D(2026, 12, 6), now)
        with at(2026, 12, 9):  # Wednesday: 1-3 came before, 1 was learned
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Catch up")
        catch_up = response.content.decode().split("Catch up", 1)[1]
        self.assertIn("Yehoshua 2", catch_up)
        self.assertIn("Yehoshua 3", catch_up)
        self.assertNotIn("Yehoshua 1<", catch_up)

    def test_continue_where_you_stopped(self) -> None:
        self.schedule(D(2026, 12, 6))
        save_position(
            self.learner, self.recordings[10].pk, 872, 1800, 0, D(2026, 12, 7)
        )
        with at(2026, 12, 8):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Continue Yehoshua 11")
        self.assertContains(response, "at 14:32")

    def test_a_learner_sees_only_their_own(self) -> None:
        other = make_learner("leah")
        Schedule.objects.create(
            owner=other, name="Tehillim", track="tehillim", start_date=D(2026, 12, 6)
        )
        response = self.client.get("/accounts/today/")
        self.assertContains(response, "Choose a schedule")


class TodayTabsStyleTests(SimpleTestCase):
    def test_the_tab_labels_wrap_instead_of_clipping(self) -> None:
        """On a phone the four tabs used to sit in one scrolling row and
        'Account' was cut off with no hint. They wrap, and a label never shrinks.
        """
        css = (Path(__file__).parent / "static/web/css/learner.css").read_text()
        block = css[
            css.index(".learner-tabs {") : css.index(".learner-tabs a[aria-current]")
        ]
        self.assertIn("flex-wrap: wrap", block)
        self.assertIn("min-width: max-content", block)
        self.assertNotIn("overflow-x: auto", block)
