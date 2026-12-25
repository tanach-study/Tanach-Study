import datetime
import json
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from tssite.core.files import cdn_url
from tssite.progress.api import RecordingPosition
from tssite.schedules.api import daily_plan, parasha_of_week
from tssite.testing import make_recording
from web.views import today as today_view

from .test_accounts import GOOGLE_ON

if TYPE_CHECKING:
    from django.test.client import _MonkeyPatchedWSGIResponse

START = datetime.date(2026, 12, 6)  # a Sunday


def clock(day: datetime.date, hour: int = 9) -> AbstractContextManager[object]:
    moment = datetime.datetime(
        day.year, day.month, day.day, hour, tzinfo=datetime.UTC
    ) + datetime.timedelta(hours=5)
    return mock.patch.object(today_view, "_now", return_value=moment)


class ScheduleRuleTests(TestCase):
    def setUp(self) -> None:
        for unit in range(1, 31):
            make_recording(unit=str(unit))

    def test_two_perakim_a_day_in_order_every_day_but_tisha_bav(self) -> None:
        self.assertEqual(
            daily_plan(START, START).perakim,
            (("yehoshua", "1"), ("yehoshua", "2")),
        )

        def on(days: int) -> tuple[tuple[str, str], ...]:
            return daily_plan(START + datetime.timedelta(days=days), START).perakim

        self.assertEqual(on(5), (("yehoshua", "11"), ("yehoshua", "12")))  # a Friday
        # Shabbat is a study day
        self.assertEqual(on(6), (("yehoshua", "13"), ("yehoshua", "14")))
        self.assertEqual(on(7), (("yehoshua", "15"), ("yehoshua", "16")))
        # the last pair, then nothing until the next Simhat Torah
        self.assertEqual(on(14), (("yehoshua", "29"), ("yehoshua", "30")))
        gap = daily_plan(START + datetime.timedelta(days=15), START)
        self.assertEqual(gap.perakim, ())
        self.assertEqual(gap.note, "The next cycle starts October 23")
        # Tisha B'Av has none
        self.assertEqual(daily_plan(datetime.date(2027, 8, 12), START).perakim, ())

    def test_before_the_start_there_is_no_class(self) -> None:
        plan = daily_plan(START - datetime.timedelta(days=1), START)
        self.assertEqual(plan.perakim, ())
        self.assertIn("Starts", plan.note)

    def test_this_weeks_parasha(self) -> None:
        week = parasha_of_week(datetime.date(2026, 12, 9))
        assert week is not None
        self.assertEqual(week.name_en, "Miketz")
        self.assertEqual(week.shabbat, datetime.date(2026, 12, 12))
        self.assertEqual(week.parashot, (("bereshit", "miketz"),))
        # Shabbat itself belongs to its own week
        self.assertEqual(parasha_of_week(week.shabbat), week)

    def test_a_double_parasha_has_two_pages(self) -> None:
        # 2029 is not a leap year, so Tazria and Metzora are read together
        week = parasha_of_week(datetime.date(2029, 4, 18))
        assert week is not None
        self.assertEqual(week.parashot, (("vayikra", "tazria"), ("vayikra", "metzora")))

    def test_a_holiday_shabbat_has_no_parasha(self) -> None:
        self.assertIsNone(parasha_of_week(datetime.date(2027, 4, 22)))


@override_settings(**GOOGLE_ON, ACCOUNTS_HOST="", DAILY_TANACH_START=START)
class TodayPageTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user(
            "dina", first_name="Dina", password="x"
        )
        self.first = make_recording(unit="1")
        for unit in range(2, 31):
            make_recording(unit=str(unit))
        make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="miketz",
            unit_title="Miketz",
        )

    def test_needs_a_sign_in(self) -> None:
        response = self.client.get("/accounts/today/")
        self.assertRedirects(
            response,
            "/accounts/login/?next=/accounts/today/",
            fetch_redirect_response=False,
        )

    def test_is_never_cached(self) -> None:
        self.client.force_login(self.user)
        with clock(START):
            response = self.client.get("/accounts/today/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("private", response["Cache-Control"])
        self.assertIn("noindex", response["X-Robots-Tag"])

    def test_shows_the_two_perakim_and_the_parasha(self) -> None:
        self.client.force_login(self.user)
        with clock(datetime.date(2026, 12, 9)):  # a Wednesday, three learning days in
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Good morning, Dina")
        self.assertContains(response, "Today's two perakim")
        # perakim 7 and 8 wrap round a three-perek cycle
        self.assertContains(response, "/tanach-study/perakim/yehoshua/")
        self.assertContains(response, "Parashat Miketz")
        self.assertContains(response, "/parasha-study/perakim/bereshit/miketz/")

    def test_a_day_off_says_so(self) -> None:
        self.client.force_login(self.user)
        with clock(datetime.date(2027, 8, 12)):  # Tisha B'Av, and between cycles
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "The next cycle starts October 23")

    def test_continue_card_offers_the_recording_they_stopped(self) -> None:
        self.client.force_login(self.user)
        with clock(START):
            self.assertNotContains(
                self.client.get("/accounts/today/"), "Continue where you stopped"
            )
        RecordingPosition.objects.create(
            user=self.user,
            recording=self.first,
            position_seconds=125,
            duration_seconds=600,
        )
        with clock(START):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Continue where you stopped")
        self.assertContains(response, "2:05")
        self.assertContains(response, "7:55 left")

    def test_continue_card_plays_in_the_dock_from_where_they_stopped(self) -> None:
        self.first.audio = "archives/Yehoshua/yehoshua-1.mp3"
        self.first.save()
        RecordingPosition.objects.create(
            user=self.user,
            recording=self.first,
            position_seconds=125,
            duration_seconds=600,
        )
        self.client.force_login(self.user)
        with (
            clock(START),
            mock.patch.object(
                today_view, "file_url", side_effect=lambda f: cdn_url(str(f))
            ),
        ):
            html = self.client.get("/accounts/today/").content.decode()
        card = html.split('class="today-card today-continue"')[1].split("</section>")[0]
        # dock.js turns the <audio> into a play button; it resumes at the saved place
        self.assertIn(f'data-recording="{self.first.id}"', card)
        self.assertIn('data-page="/tanach-study/perakim/yehoshua/1/"', card)
        self.assertIn('<audio src="https://', card)
        self.assertIn("Open the perek", card)
        # The dock and its scripts are on the Today page
        self.assertIn("web/js/dock-prefs.js", html)
        self.assertIn("web/js/dock-resume.js", html)

    def test_another_learners_place_is_not_shown(self) -> None:
        other = get_user_model().objects.create_user("other", password="x")
        RecordingPosition.objects.create(
            user=other, recording=self.first, position_seconds=125, duration_seconds=600
        )
        self.client.force_login(self.user)
        with clock(START):
            response = self.client.get("/accounts/today/")
        self.assertNotContains(response, "Continue where you stopped")


@override_settings(**GOOGLE_ON, ACCOUNTS_HOST="")
class PositionTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("dina", password="x")
        self.recording = make_recording(unit="1")

    def post(self, body: str, content_type: str = "application/json") -> int:
        return self.client.post(
            "/accounts/position/", body, content_type=content_type
        ).status_code

    def good(self, where: int = 100, duration: int = 600) -> str:
        return (
            f'{{"recording": {self.recording.id}, "position": {where},'
            f' "duration": {duration}}}'
        )

    def test_anonymous_visitors_get_a_401(self) -> None:
        self.assertEqual(self.post(self.good()), 401)
        self.assertFalse(RecordingPosition.objects.exists())

    def test_saves_and_updates_one_row(self) -> None:
        self.client.force_login(self.user)
        self.assertEqual(self.post(self.good(100)), 200)
        self.assertEqual(self.post(self.good(200)), 200)
        row = RecordingPosition.objects.get()
        self.assertEqual((row.user, row.position_seconds), (self.user, 200))

    def test_a_finished_recording_is_forgotten(self) -> None:
        self.client.force_login(self.user)
        self.post(self.good(100))
        self.assertEqual(self.post(self.good(595)), 200)
        self.assertFalse(RecordingPosition.objects.exists())

    def test_bad_requests(self) -> None:
        self.client.force_login(self.user)
        self.assertEqual(self.post("not json"), 400)
        self.assertEqual(self.post('{"recording": 1}'), 400)
        self.assertEqual(self.post(self.good(-5)), 400)
        self.assertEqual(self.post(self.good(10, 0)), 400)
        self.assertEqual(
            self.post('{"recording": 999999, "position": 50, "duration": 600}'), 404
        )

    def test_starting_over_forgets_the_old_place(self) -> None:
        self.client.force_login(self.user)
        self.post(self.good(300))
        self.assertEqual(self.post(self.good(4)), 200)
        self.assertFalse(RecordingPosition.objects.exists())

    def get(self, query: str) -> "_MonkeyPatchedWSGIResponse":
        return self.client.get(f"/accounts/position/{query}")

    def test_any_device_can_ask_where_the_learner_stopped(self) -> None:
        other = make_recording(unit="2")
        self.client.force_login(self.user)
        self.post(self.good(300))
        response = self.get(f"?recordings={self.recording.id},{other.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        answer = json.loads(response.content)
        row = RecordingPosition.objects.get()
        # Only recordings with a place; times are the server's, in milliseconds
        self.assertEqual(
            answer["positions"],
            {
                str(self.recording.id): {
                    "position": 300,
                    "duration": 600,
                    "updated": int(row.updated_at.timestamp() * 1000),
                }
            },
        )
        self.assertGreaterEqual(
            answer["now"], answer["positions"][str(self.recording.id)]["updated"]
        )

    def test_another_learners_place_is_never_answered(self) -> None:
        other = get_user_model().objects.create_user("other", password="x")
        RecordingPosition.objects.create(
            user=other,
            recording=self.recording,
            position_seconds=125,
            duration_seconds=600,
        )
        self.client.force_login(self.user)
        self.assertEqual(
            json.loads(self.get(f"?recordings={self.recording.id}").content)[
                "positions"
            ],
            {},
        )

    def test_asking_needs_a_sign_in_and_good_ids(self) -> None:
        self.assertEqual(self.get(f"?recordings={self.recording.id}").status_code, 401)
        self.client.force_login(self.user)
        self.assertEqual(self.get("?recordings=1,x").status_code, 400)
        self.assertEqual(json.loads(self.get("").content)["positions"], {})

    def test_only_get_and_post(self) -> None:
        self.client.force_login(self.user)
        self.assertEqual(self.client.put("/accounts/position/").status_code, 405)


class DayBoundaryTests(TestCase):
    def test_new_day_starts_at_five_new_york_time_without_daylight_saving(self) -> None:
        user = get_user_model().objects.create_user("dina", password="x")
        self.client.force_login(user)
        for hour_utc, expected in ((8, "Tuesday, July 14"), (9, "Wednesday, July 15")):
            moment = datetime.datetime(2026, 7, 15, hour_utc, tzinfo=datetime.UTC)
            with (
                override_settings(**GOOGLE_ON, ACCOUNTS_HOST=""),
                mock.patch.object(today_view, "_now", return_value=moment),
            ):
                self.assertContains(self.client.get("/accounts/today/"), expected)

    def test_the_shared_cycle_starts_on_shemini_atzeret_in_israel(self) -> None:
        from django.conf import settings

        self.assertEqual(settings.DAILY_TANACH_START, datetime.date(2026, 10, 3))
