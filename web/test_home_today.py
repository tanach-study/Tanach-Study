"""The home page's Today block: today's two perakim, and a way to start without them."""

import datetime
from unittest import mock

from django.test import TestCase, override_settings

from tssite.testing import make_recording
from web.views import home_today

START = datetime.date(2026, 12, 9)  # a Wednesday


def _at(day: datetime.date, hour: int = 12) -> datetime.datetime:
    """`hour` o'clock in New York (UTC-4 here) on `day`."""
    return datetime.datetime(
        day.year, day.month, day.day, hour + 4, tzinfo=datetime.UTC
    )


@override_settings(DAILY_TANACH_START=START)
class TodayBlockTests(TestCase):
    def _get(self, now: datetime.datetime) -> str:
        with mock.patch.object(home_today, "_now", return_value=now):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def _seed(self) -> None:
        for n in range(1, 7):
            make_recording(unit=str(n))

    def test_shows_todays_two_perakim_with_a_start_button(self) -> None:
        self._seed()
        html = self._get(_at(START))
        self.assertIn("Today's learning", html)
        self.assertIn("Wednesday, December 9", html)
        self.assertIn('href="/tanach-study/perakim/yehoshua/1/">Yehoshua 1', html)
        self.assertIn('href="/tanach-study/perakim/yehoshua/2/">Yehoshua 2', html)
        self.assertIn(
            'href="/tanach-study/perakim/yehoshua/1/">Start today&#x27;s learning',
            html.replace("'", "&#x27;"),
        )

    def test_the_next_day_brings_the_next_two(self) -> None:
        self._seed()
        html = self._get(_at(START + datetime.timedelta(days=1)))
        self.assertIn("/tanach-study/perakim/yehoshua/3/", html)
        self.assertNotIn("/tanach-study/perakim/yehoshua/1/", html)

    def test_after_the_last_perek_it_says_when_the_next_cycle_starts(self) -> None:
        self._seed()  # six perakim: three days, then none until Simchat Torah
        html = self._get(_at(START + datetime.timedelta(days=10)))
        self.assertIn("The next cycle starts October 23", html)
        self.assertIn('href="/tanach-study/">Start learning', html)

    def test_before_the_start_date_it_says_when_it_starts(self) -> None:
        html = self._get(_at(START - datetime.timedelta(days=2)))
        self.assertIn("Starts December 9", html)
        self.assertIn("Start learning", html)

    def test_a_new_day_is_released_at_five_in_the_morning_in_new_york(self) -> None:
        self._seed()
        early = self._get(_at(START + datetime.timedelta(days=1), hour=3))
        self.assertIn("Wednesday, December 9", early)

    def test_is_cached_like_a_database_page(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response["Cache-Control"].count("s-maxage=300"), 1)

    def test_other_marketing_pages_have_no_block(self) -> None:
        self.assertNotIn(
            "Today's learning", self.client.get("/about/").content.decode()
        )
