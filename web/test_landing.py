"""The program landing pages: the landing block, and the class each one starts with."""

import datetime
import json
import re
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from tssite.schedules.api import DailyPlan
from tssite.testing import make_recording
from web.schemas import DATA_DIR, LandingBlock, marketing_pages
from web.views import home_today, landing

START = datetime.date(2026, 12, 9)  # a Wednesday, in the week of Miketz


def _at(day: datetime.date, hour: int = 12) -> datetime.datetime:
    """`hour` o'clock in New York (UTC-4 here) on `day`."""
    return datetime.datetime(
        day.year, day.month, day.day, hour + 4, tzinfo=datetime.UTC
    )


@override_settings(DAILY_TANACH_START=START)
class LandingTodayTests(TestCase):
    def _get(self, path: str, day: datetime.date = START) -> str:
        with mock.patch.object(home_today, "_now", return_value=_at(day)):
            response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        start = html.index('<section class="landing')
        return html[start : html.index("</section>", start)]

    def test_every_program_has_one_landing(self) -> None:
        programs = [
            page.landing.program
            for page in marketing_pages().values()
            if page.landing is not None
        ]
        self.assertEqual(
            sorted(programs),
            sorted(
                [
                    "tanach",
                    "parasha",
                    "parasha-plus",
                    "tehillim",
                    "mishna",
                    "talmud",
                    "sefer",
                    "emunah",
                ]
            ),
        )

    def test_tanach_starts_with_todays_perakim(self) -> None:
        for n in range(1, 7):
            make_recording(unit=str(n))
        html = self._get("/tanach-study/")
        self.assertIn("Today&#x27;s class", html)
        self.assertIn("Wednesday, December 9", html)
        self.assertIn('href="/tanach-study/perakim/yehoshua/2/">Yehoshua 2', html)
        self.assertIn(
            '<a class="button" href="/tanach-study/perakim/yehoshua/1/">Start</a>', html
        )

    def test_tanach_without_a_class_today_starts_at_the_beginning(self) -> None:
        html = self._get("/tanach-study/", START - datetime.timedelta(days=2))
        self.assertIn("Start here", html)
        self.assertIn(
            'href="/tanach-study/sefarim/yehoshua/">Start with Yehoshua', html
        )

    def test_tehillim_shows_only_a_perek_of_tehillim(self) -> None:
        make_recording(
            division="ketuvim", section="tehillim", section_title="Tehillim", unit="23"
        )
        make_recording(unit="1")
        plan = DailyPlan(START, (("yehoshua", "1"), ("tehillim", "23")))
        with mock.patch.object(landing, "daily_plan", return_value=plan):
            html = self._get("/tehillim-study/")
        self.assertIn("Today&#x27;s class", html)
        self.assertIn('href="/tanach-study/perakim/tehillim/23/">Tehillim 23', html)
        self.assertNotIn("yehoshua", html)

    def test_tehillim_outside_tehillim_starts_at_perek_one(self) -> None:
        make_recording(unit="1")
        html = self._get("/tehillim-study/")
        self.assertIn("Start here", html)
        self.assertIn(
            'href="/tanach-study/perakim/tehillim/1/">Start at Tehillim 1', html
        )

    def test_parasha_starts_with_todays_part(self) -> None:
        html = self._get("/parasha-study/")  # Wednesday of Miketz: part 4
        self.assertIn("Today&#x27;s class", html)
        self.assertIn(
            'href="/parasha-study/perakim/bereshit/miketz/?part=4">Miketz, part 4', html
        )

    def test_parasha_on_shabbat_reviews_the_week(self) -> None:
        html = self._get("/parasha-study/", datetime.date(2026, 12, 12))
        self.assertIn("Shabbat: review this week", html)
        self.assertIn('href="/parasha-study/daily/">See this week', html)

    def test_parasha_plus_lists_this_weeks_tracks(self) -> None:
        make_recording(
            division="parasha",
            segment="archaeology",
            section="bereshit",
            unit="miketz",
            audio="archives/parasha/archaeology/miketz.mp3",
        )
        # a class listed but never recorded is not offered
        make_recording(
            division="parasha", segment="missvot", section="bereshit", unit="miketz"
        )
        html = self._get("/parasha-plus-study/")
        self.assertIn("This week", html)
        self.assertIn("Parashat Miketz", html)
        self.assertIn(
            'href="/parasha-plus-study/sefarim/archaeology/bereshit/?part=miketz"', html
        )
        self.assertNotIn("/parasha-plus-study/sefarim/missvot/", html)

    def test_mishna_and_talmud_show_their_latest_class(self) -> None:
        for program, path in (
            ("mishna", "/mishna-study/"),
            ("talmud", "/talmud-study/"),
        ):
            with self.subTest(program):
                html = self._get(path)
                self.assertIn("Start here", html)  # nothing recorded yet
                make_recording(
                    division=program,
                    segment="zeraim",
                    section="berachot",
                    unit="2",
                    date=datetime.datetime(2026, 11, 1, tzinfo=datetime.UTC),
                )
                html = self._get(path)
                self.assertIn("Latest class", html)
                self.assertIn('class="button"', html)

    def test_sefer_and_emunah_start_at_their_first_page(self) -> None:
        for path, start in (
            ("/sefer-study/", 'href="/sefer-study-torah/">Start with the Torah'),
            ("/emunah-study/", 'href="/emunah-study/intro/">Watch episode 1'),
        ):
            with self.subTest(path):
                html = self._get(path)
                self.assertIn("Start here", html)
                self.assertIn(start, html)

    def test_landings_that_read_the_database_are_cached_for_minutes(self) -> None:
        for path, seconds in (
            ("/tanach-study/", 300),
            ("/parasha-study/", 300),
            ("/parasha-plus-study/", 300),
            ("/tehillim-study/", 300),
            ("/mishna-study/", 300),
            ("/talmud-study/", 300),
            ("/sefer-study/", 1800),
            ("/emunah-study/", 1800),
        ):
            with self.subTest(path):
                cache = self.client.get(path)["Cache-Control"]
                self.assertIn(f"s-maxage={seconds}", cache)

    def test_talmud_parts_list_moved_under_the_landing(self) -> None:
        self.assertContains(self.client.get("/talmud-study/parts/"), "talmudgold")
        self.assertContains(
            self.client.get("/talmud-study/"), 'href="/talmud-study/parts/"'
        )


REMOVED = (
    "/events/",
    "/events/3-nights-of-preparation/",
    "/events/17-tamuz-day-of-learning/",
    "/events/rosh-hashana/",
    "/new-page/",
    "/mishna-study2/",
    "/mishna-introductions/",
    "/emunah-study-landing/",
    "/parasha-study-new-landing-page/",
    "/parsha-study-new-landing-page-parshat-bo/",
)


class RemovedPagesTests(TestCase):
    def test_removed_pages_are_not_found(self) -> None:
        for path in REMOVED:
            with self.subTest(path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_nothing_links_to_a_removed_page(self) -> None:
        for page in marketing_pages().values():
            html = self.client.get(page.path).content.decode()
            for path in REMOVED:
                with self.subTest(page=page.path, link=path):
                    self.assertNotIn(f'href="{path}"', html)


# The only sites outside Tanach Study that the marketing pages may link to
ALLOWED_HOSTS = {
    "podcasts.apple.com",  # the podcast show links
    "open.spotify.com",
    "chat.whatsapp.com",  # the WhatsApp groups on /signup/ and /mishna-study/
    "donorbox.org",  # /donate/
    "creativecommons.org",  # /terms/
    "www.sefaria.org",
    "www.hatanakh.com",  # the map on /map/
    "www.youtube.com",
    "youtu.be",
    "tanachstudy.com",
    "www.tanachstudy.com",
}


class OutsideLinkTests(SimpleTestCase):
    def test_pages_link_only_to_allowed_sites(self) -> None:
        text = (DATA_DIR / "marketing" / "pages.json").read_text()
        hosts = {h.lower() for h in re.findall(r"https?://([^/\"\\\s<>?#]+)", text)}
        self.assertLessEqual(hosts, ALLOWED_HOSTS, hosts - ALLOWED_HOSTS)

    def test_youtube_redirects_to_other_sites_are_not_allowed(self) -> None:
        text = (DATA_DIR / "marketing" / "pages.json").read_text()
        self.assertNotIn("youtube.com/redirect", text)

    def test_the_map_link_is_only_on_the_map_page(self) -> None:
        for key, page in marketing_pages().items():
            with self.subTest(key):
                found = "hatanakh.com" in json.dumps(page.model_dump())
                self.assertEqual(found, page.path == "/map/")


class LandingBlockTests(SimpleTestCase):
    def test_an_unknown_program_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            LandingBlock.model_validate(
                {
                    "type": "landing",
                    "program": "nope",
                    "tagline": "x",
                    "start": {"label": "Go", "href": "/"},
                }
            )

    def test_only_none_is_static(self) -> None:
        block = {
            "type": "landing",
            "program": "sefer",
            "tagline": "x",
            "start": {"label": "Go", "href": "/"},
        }
        self.assertFalse(LandingBlock.model_validate(block).reads_database)
        block["today"] = "latest"
        self.assertTrue(LandingBlock.model_validate(block).reads_database)
