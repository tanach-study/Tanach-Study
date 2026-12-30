"""The Shabbat packet: a week of the daily Tanach with its summaries, to print."""

import datetime
from unittest import mock

from django.test import TestCase, override_settings

from tssite.library.api import PerekSummary, SummaryStatus, Unit, summaries
from tssite.testing import make_recording
from web.views import home_today, shabbat_packet

START = datetime.date(2026, 12, 6)  # a Sunday
URL = "/tanach-study/shabbat-packet/"

# Test fixtures only: not real summaries from the group.
SUMMARY = (
    "Yehoshua Chapter 1 | *TEST FIXTURE heading*\n\n"
    "TEST FIXTURE: first paragraph.\n\n"
    "TEST FIXTURE: see https://www.sefaria.org/Joshua.1?lang=bi&with=all for more.\n\n"
    "TEST FIXTURE: third paragraph."
)


def _at(day: datetime.date) -> datetime.datetime:
    """Noon in New York (UTC-4 here) on `day`."""
    return datetime.datetime(day.year, day.month, day.day, 16, tzinfo=datetime.UTC)


@override_settings(DAILY_TANACH_START=START)
class ShabbatPacketTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 21):
            make_recording(unit=str(n))
        unit = Unit.objects.get(book__slug="yehoshua", slug="1")
        PerekSummary.objects.create(
            unit=unit, body=SUMMARY, status=SummaryStatus.PUBLISHED
        )
        draft = Unit.objects.get(book__slug="yehoshua", slug="2")
        PerekSummary.objects.create(unit=draft, body="TEST FIXTURE: a draft.")

    def _get(self, query: str = "", today: datetime.date = START) -> str:
        with mock.patch.object(home_today, "_now", return_value=_at(today)):
            response = self.client.get(URL + query)
        self.assertEqual(response.status_code, 200)
        self.assertIn("s-maxage", response["Cache-Control"])
        return response.content.decode()

    def test_the_week_sunday_to_shabbat_with_every_perek(self) -> None:
        html = self._get()
        self.assertIn("December 6 – December 12, 2026", html)
        # Seven learning days, two perakim each, one page apiece
        self.assertEqual(html.count('<article class="packet-perek">'), 14)
        self.assertIn('href="/tanach-study/perakim/yehoshua/14/">Yehoshua 14', html)
        self.assertNotIn("yehoshua/15/", html)

    def test_the_summary_is_whole_with_links_shown_as_their_site(self) -> None:
        html = self._get()
        self.assertIn("<h3>Yehoshua Chapter 1 | <strong>TEST FIXTURE heading", html)
        self.assertIn("TEST FIXTURE: third paragraph.", html)
        self.assertIn(">sefaria.org</a> for more.", html)
        self.assertNotIn(">https://www.sefaria.org", html)

    def test_drafts_are_not_printed(self) -> None:
        html = self._get()
        self.assertNotIn("a draft", html)
        self.assertIn("13 perakim in this week have no summary yet.", html)

    def test_any_day_of_the_week_shows_the_week_that_ends_on_its_shabbat(
        self,
    ) -> None:
        friday = START + datetime.timedelta(days=5)
        self.assertIn("December 6 – December 12", self._get(today=friday))

    def test_the_week_parameter_picks_another_week(self) -> None:
        html = self._get("?week=2026-12-16")
        self.assertIn("December 13 – December 19, 2026", html)
        self.assertIn("Yehoshua 15", html)
        self.assertNotIn("yehoshua/14/", html)
        self.assertIn(f'{URL}?week=2026-12-13"', html)  # canonical

    def test_a_bad_week_shows_this_week(self) -> None:
        self.assertIn("December 6 – December 12", self._get("?week=nonsense"))

    def test_a_page_for_paper(self) -> None:
        html = self._get()
        self.assertNotIn("top-menu", html)
        self.assertNotIn("dock", html)
        self.assertIn("data-print", html)


class WeekStartTests(TestCase):
    def test_sunday_on_or_before(self) -> None:
        sunday = datetime.date(2026, 12, 27)
        for offset in range(7):
            day = sunday + datetime.timedelta(days=offset)
            self.assertEqual(shabbat_packet.week_start(day), sunday)


class PrintedSummaryTests(TestCase):
    def test_long_links_print_as_their_site(self) -> None:
        unit = make_recording(unit="1").part.unit
        row = PerekSummary.objects.create(
            unit=unit, body="See https://www.example.org/a/b?c=d. Done."
        )
        (html,) = summaries.printed(row).paragraphs
        self.assertEqual(
            html,
            'See <a href="https://www.example.org/a/b?c=d" '
            'rel="noopener nofollow" target="_blank">example.org</a>. Done.',
        )
