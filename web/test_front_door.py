"""N1: the front door (the top bar on every public page and the home page's
Today block). It is on by default: only the links inside it follow a flag."""

import datetime
import io
import re
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from tssite.content.api import PerekSummary, Status
from tssite.schedules.api import Schedule, weeks_file
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_recording

D = datetime.date


def clock(
    year: int, month: int, day: int, hour: int = 15
) -> "mock._patch[mock.MagicMock]":
    moment = datetime.datetime(year, month, day, hour, tzinfo=datetime.UTC)
    return mock.patch("web.views.front_door._now", return_value=moment)


def bar(page: str) -> str:
    match = re.search(r'<nav class="front-door".*?</nav>', page, re.S)
    assert match, "no top bar"
    return match.group(0)


def links(page: str) -> list[str]:
    return re.findall(r'<a href="([^"]+)">', bar(page))


# Pages of both layouts: marketing/base.html and web/base.html
PUBLIC_PAGES = (
    "/",
    "/about/",
    "/schedules/",
    "/videos/",
    "/teachers/",
    "/library/",
    "/search/",
    "/tanach-study/teamim/",
    "/parasha-study/this-week/",
    "/privacy/",
    "/no-such-page/",
)


@override_settings(**CDN_STORAGE)
class TopBarTests(TestCase):
    @override_settings(**GOOGLE_ON)
    def test_every_public_page_has_the_bar_in_order(self) -> None:
        for path in PUBLIC_PAGES:
            with self.subTest(path=path):
                response = self.client.get(path)
                page = response.content.decode()
                self.assertEqual(
                    links(page),
                    [
                        "/accounts/login/",
                        "/accounts/today/",
                        "/accounts/me/",
                        "/schedules/",
                        "/videos/",
                        "/teachers/",
                        "/tanach-study/teamim/",
                        "/library/",
                        "/search/",
                    ],
                )

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_no_sign_in_links_while_sign_in_is_off(self) -> None:
        # /accounts/ is a 404 then, so nothing may link to it
        for path in ("/", "/library/"):
            with self.subTest(path=path):
                found = links(self.client.get(path).content.decode())
                self.assertFalse([u for u in found if u.startswith("/accounts/")])
                self.assertEqual(found[0], "/schedules/")

    @override_settings(**GOOGLE_ON)
    def test_the_signed_in_links_are_hidden_until_the_browser_asks(self) -> None:
        page = bar(self.client.get("/").content.decode())
        self.assertIn(
            '<li data-signed-out><a href="/accounts/login/">Sign in</a></li>', page
        )
        self.assertIn(
            '<li data-signed-in hidden><a href="/accounts/today/">Today</a></li>', page
        )
        self.assertIn(
            '<li data-signed-in hidden><a href="/accounts/me/">My learning</a></li>',
            page,
        )

    @override_settings(**GOOGLE_ON)
    def test_the_page_is_the_same_and_cacheable_for_a_signed_in_visitor(self) -> None:
        anonymous = self.client.get("/about/")
        self.client.cookies["ts_signed_in"] = "1"
        signed_in = self.client.get("/about/")
        self.assertEqual(anonymous.content, signed_in.content)
        self.assertNotIn("Set-Cookie", signed_in.headers)
        self.assertIn("s-maxage", signed_in["Cache-Control"])

    def test_every_link_in_the_bar_is_a_page_that_exists(self) -> None:
        with override_settings(**GOOGLE_ON):
            found = links(self.client.get("/").content.decode())
            for url in found:
                if url.startswith("/accounts/"):
                    continue  # private pages send a visitor to sign in
                with self.subTest(url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_the_hebrew_pages_have_the_bar_too(self) -> None:
        with override_settings(HEBREW_INTERFACE_ENABLED=True):
            page = self.client.get("/he/library/").content.decode()
        self.assertIn("/he/schedules/", links(page))


@override_settings(**CDN_STORAGE)
class FooterTests(TestCase):
    def test_privacy_and_terms_are_in_both_footers(self) -> None:
        for path in ("/about/", "/library/"):
            with self.subTest(path=path):
                page = self.client.get(path).content.decode()
                self.assertIn('href="/privacy/"', page.split("<footer", 1)[1])
                self.assertIn('href="/terms/"', page.split("<footer", 1)[1])

    def test_the_pages_they_point_to_exist(self) -> None:
        for path in ("/privacy/", "/terms/"):
            self.assertEqual(self.client.get(path).status_code, 200)

    @override_settings(SEE_IT_ENABLED=False)
    def test_credits_only_while_see_it_is_on(self) -> None:
        self.assertNotIn(
            "/credits/images/", self.client.get("/about/").content.decode()
        )
        with override_settings(SEE_IT_ENABLED=True):
            page = self.client.get("/about/").content.decode()
        self.assertIn('href="/credits/images/"', page)


@override_settings(**GOOGLE_ON, **CDN_STORAGE, SHNAYIM_START_DATE="2026-12-06")
class TodayBlockTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 31):
            make_recording(unit=str(n), audio=f"y/{n}.mp3")
        call_command("seed_featured_schedules", stdout=io.StringIO())
        unit = Schedule.objects.get(slug="shnayim-leyom")
        self.assertTrue(unit.is_featured)

    def home(self, when: tuple[int, int, int] = (2026, 12, 8)) -> str:
        with clock(*when):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_the_two_perakim_with_the_summary(self) -> None:
        first = make_recording(unit="5", audio="y/5b.mp3").part.unit
        PerekSummary.objects.create(
            unit=first,
            body="Yehoshua circumcises the people.\n\nThen they keep Pesach.",
            source_name="Tanach Study",
            status=Status.PUBLISHED,
        )
        PerekSummary.objects.create(
            unit=first,
            body="A draft nobody approved.",
            source_name="Draft",
            status=Status.DRAFT,
        )
        page = self.home()
        # Tue Dec 8 is the third learning day: perakim 5 and 6
        self.assertIn("Yehoshua 5", page)
        self.assertIn("Yehoshua 6", page)
        self.assertNotIn("Yehoshua 4<", page)
        self.assertIn("Yehoshua circumcises the people.", page)
        self.assertNotIn("Then they keep Pesach.", page)
        self.assertNotIn("A draft nobody approved.", page)
        self.assertIn('href="/schedules/shnayim-leyom/"', page)

    def test_this_weeks_parasha_and_haftara_with_sephardim_first(self) -> None:
        page = self.home()
        self.assertIn("Miketz", page)
        self.assertIn('lang="he" dir="rtl">מקץ', page)
        self.assertIn("I Kings 7:40-50", page)
        self.assertIn('href="/parasha-study/this-week/"', page)

    def test_the_haftara_is_sephardim_first_when_the_customs_differ(self) -> None:
        week = next(
            w
            for w in weeks_file().diaspora
            if w.haftara_sephardi != w.haftara_ashkenazi
        )
        page = self.home((week.shabbat.year, week.shabbat.month, week.shabbat.day - 1))
        self.assertLess(page.index("Sephardim:"), page.index("Ashkenazim:"))

    def test_links_to_the_daily_parasha_and_todays_daf(self) -> None:
        page = self.home()
        self.assertIn('href="/schedules/daily-parasha/"', page)
        self.assertIn('href="/talmud-study/today/"', page)
        self.assertRegex(page, r"Today's daf</a>: [A-Za-z' ]+ \d+")

    def test_shabbat_has_no_class_and_the_daf_still_runs(self) -> None:
        page = self.home((2026, 12, 12))
        self.assertIn("No class today: Shabbat", page)
        self.assertNotIn("Yehoshua 7", page)
        self.assertIn('href="/talmud-study/today/"', page)

    def test_a_schedule_that_is_not_seeded_is_left_out(self) -> None:
        Schedule.objects.filter(is_featured=True).delete()
        page = self.home()
        self.assertEqual(
            page.count('class="today-card"'), 2
        )  # the week, and keep going
        self.assertNotIn("/schedules/shnayim-leyom/", page)
        self.assertNotIn("/schedules/daily-parasha/", page)

    def test_the_whatsapp_button_only_when_the_link_is_set(self) -> None:
        self.assertNotIn("Join the WhatsApp group", self.home())
        with override_settings(WHATSAPP_GROUP_URL="https://chat.whatsapp.com/abc"):
            page = self.home()
        self.assertIn('href="https://chat.whatsapp.com/abc"', page)
        self.assertIn("Join the WhatsApp group", page)

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_no_link_to_the_accounts_while_sign_in_is_off(self) -> None:
        self.assertNotIn("/accounts/", self.home())

    def test_the_block_is_on_the_home_page_only_and_cached_briefly(self) -> None:
        with clock(2026, 12, 8):
            home = self.client.get("/")
            about = self.client.get("/about/")
        self.assertNotIn('class="today"', about.content.decode())
        self.assertIn('class="today"', home.content.decode())
        self.assertIn("s-maxage=300", home["Cache-Control"])
        self.assertIn("s-maxage=1800", about["Cache-Control"])
        self.assertNotIn("Set-Cookie", home.headers)

    def test_the_summary_is_a_published_one_only(self) -> None:
        self.assertEqual(PerekSummary.objects.count(), 0)
        self.assertNotIn("today-summary", self.home())
