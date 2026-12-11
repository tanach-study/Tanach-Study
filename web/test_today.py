"""The home page's Today block: today's class, and a way to start without one."""

import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from tssite.models import Schedule
from tssite.testing import make_recording

# A Wednesday that is not a holiday
WEDNESDAY = datetime.datetime(2026, 12, 9, 12, 0, tzinfo=ZoneInfo("America/New_York"))


class TodayBlockTests(TestCase):
    def _get(self, now: datetime.datetime = WEDNESDAY) -> str:
        with mock.patch("web.views.today._now", return_value=now):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_no_schedule_still_offers_a_start(self) -> None:
        html = self._get()
        self.assertIn("Today's learning", html)
        self.assertIn('href="/tanach-study/">Start learning', html)
        self.assertIn("Wednesday, December 9", html)

    def test_shows_todays_class_with_a_start_button(self) -> None:
        for n in range(1, 4):
            make_recording(unit=str(n))
        Schedule.objects.create(name="Daily Nach", start_date=WEDNESDAY.date())
        html = self._get()
        self.assertIn("Yehoshua 1", html)
        self.assertIn('href="/tanach-study/perakim/yehoshua/1/">Start today', html)
        self.assertIn("Daily Nach", html)

    def test_the_second_day_is_the_second_class(self) -> None:
        for n in range(1, 4):
            make_recording(unit=str(n))
        Schedule.objects.create(
            name="Daily Nach", start_date=WEDNESDAY.date() - datetime.timedelta(days=1)
        )
        self.assertIn("/tanach-study/perakim/yehoshua/2/", self._get())

    def test_shabbat_has_no_class_but_still_a_start(self) -> None:
        make_recording()
        saturday = WEDNESDAY + datetime.timedelta(days=3)
        Schedule.objects.create(name="Daily Nach", start_date=WEDNESDAY.date())
        html = self._get(saturday)
        self.assertNotIn("Start today", html)
        self.assertIn("Start learning", html)

    @override_settings(
        STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {
                "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
            },
        }
    )
    def test_audio_player_when_the_class_has_audio(self) -> None:
        make_recording(audio="archives/Nach/yehoshua1.mp3")
        Schedule.objects.create(name="Daily Nach", start_date=WEDNESDAY.date())
        self.assertIn("<audio", self._get())

    def test_the_day_is_the_day_in_new_york(self) -> None:
        # 02:00 UTC on the 10th is still the 9th in New York
        late = datetime.datetime(2026, 12, 10, 2, 0, tzinfo=datetime.UTC)
        self.assertIn("Wednesday, December 9", self._get(late))

    def test_is_cached_like_a_database_page(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response["Cache-Control"].count("s-maxage=300"), 1)

    def test_other_marketing_pages_have_no_block(self) -> None:
        self.assertNotIn(
            "Today's learning", self.client.get("/about/").content.decode()
        )
