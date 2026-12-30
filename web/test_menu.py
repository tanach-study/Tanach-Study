"""The top menu: six words and a Sign in button on every public page, the same
for every visitor."""

import re

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from web.views.menu import MY_LEARNING_URL, sign_in_url, sub_menu, top_menu

SIX = ["Today", "Tanach", "Parasha", "Mishna", "Daf", "My Learning"]
SIGN_IN = '<a class="top-menu-sign-in" href="/accounts/login/"'


def menu_html(html: str) -> str:
    return html.split('<header class="top-menu">')[1].split("</header>")[0]


def current(path: str) -> dict[str, str]:
    return {item.label: item.current for item in top_menu(path) if item.current}


class TopMenuTests(SimpleTestCase):
    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_six_words_in_order(self) -> None:
        self.assertEqual([item.label for item in top_menu("/")], SIX)

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_my_learning_is_left_out_while_sign_in_is_off(self) -> None:
        # /accounts/ is a 404 until Google sign-in is configured
        self.assertEqual([item.label for item in top_menu("/")], SIX[:5])

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_the_page_itself_is_current_as_page(self) -> None:
        self.assertEqual(current("/"), {"Today": "page"})
        self.assertEqual(current("/tanach-study/"), {"Tanach": "page"})
        self.assertEqual(current("/parasha-study/"), {"Parasha": "page"})
        self.assertEqual(current("/mishna-study/"), {"Mishna": "page"})
        self.assertEqual(current("/talmud-study/"), {"Daf": "page"})
        self.assertEqual(current(MY_LEARNING_URL), {"My Learning": "page"})

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_pages_in_a_section_mark_their_item(self) -> None:
        cases = {
            "/schedules/": "Today",
            "/tanach-study/perakim/yehoshua/1/": "Tanach",
            "/sefer-study-navi/yehoshua/": "Tanach",
            "/parasha-study/daily/": "Parasha",
            "/parasha-plus-study/sefarim/x/y/": "Parasha",
            "/this-week/": "Parasha",
            "/mishna-study/parts/": "Mishna",
            "/mishna-study/perek/zeraim/berachot/1/": "Mishna",
            "/talmud-study/dapim/moed/megillah/2/": "Daf",
            "/yerushalmi/": "Daf",
            "/accounts/profile/": "My Learning",
        }
        for path, label in cases.items():
            with self.subTest(path=path):
                self.assertEqual(current(path), {label: "true"})

    def test_pages_outside_the_five_mark_nothing(self) -> None:
        for path in (
            "/about/",
            "/contact/",
            "/donate/",
            "/library/",
            "/teachers/",
            "/emunah-study/",
            "/nowhere/",
        ):
            with self.subTest(path=path):
                self.assertEqual(current(path), {})

    def test_today_is_only_the_home_page(self) -> None:
        # "/" is a prefix of every address; it must not mark Today everywhere
        self.assertNotIn("Today", current("/about/"))


class TopMenuPageTests(TestCase):
    def test_both_layouts_carry_the_same_menu(self) -> None:
        # /about/ is a marketing page, /library/ a study page (Materialize)
        menus = {
            path: menu_html(self.client.get(path).content.decode())
            for path in ("/about/", "/yerushalmi/")
        }
        for path, html in menus.items():
            with self.subTest(path=path):
                labels = re.findall(r'<a href="[^"]*"[^>]*>([^<]+)</a>', html)
                self.assertEqual(labels, SIX[:5])
                self.assertIn('role="navigation" aria-label="Main"', html)
                self.assertIn('class="top-menu-logo" href="/"', html)

    def test_current_item_is_marked_in_the_page(self) -> None:
        html = menu_html(self.client.get("/yerushalmi/").content.decode())
        self.assertIn('<a href="/talmud-study/" aria-current="true">Daf</a>', html)
        self.assertEqual(html.count("aria-current"), 1)

    def test_old_menu_items_are_in_the_footer(self) -> None:
        for path in ("/about/", "/yerushalmi/"):
            footer = self.client.get(path).content.decode().split("<footer")[1]
            for url in (
                "/about/",
                "/library/",
                "/signup/",
                "/donate/",
                "/contact/",
            ):
                with self.subTest(path=path, url=url):
                    self.assertIn(f'href="{url}"', footer)

    def test_the_404_page_has_the_menu(self) -> None:
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, '<header class="top-menu">', status_code=404)


@override_settings(GOOGLE_LOGIN_ENABLED=True)
class TopMenuSignedInTests(TestCase):
    def test_my_learning_is_the_same_link_signed_in_or_not(self) -> None:
        anonymous = menu_html(self.client.get("/about/").content.decode())
        self.assertIn(f'<a href="{MY_LEARNING_URL}">My Learning</a>', anonymous)
        self.client.force_login(get_user_model().objects.create_user("learner"))
        self.client.cookies["ts_signed_in"] = "1"
        signed_in = menu_html(self.client.get("/about/").content.decode())
        self.assertEqual(signed_in, anonymous)


class SignInButtonTests(TestCase):
    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_both_layouts_have_the_button_at_the_end_of_the_header(self) -> None:
        for path in ("/about/", "/library/"):
            with self.subTest(path=path):
                html = menu_html(self.client.get(path).content.decode())
                self.assertIn(SIGN_IN, html)
                # After the menu, so it sits at the right end and is tabbed last
                self.assertGreater(html.index(SIGN_IN), html.index("My Learning"))
                self.assertIn("web/js/top-menu.js", html)

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_no_button_and_no_script_while_sign_in_is_off(self) -> None:
        self.assertEqual(sign_in_url(), "")
        html = menu_html(self.client.get("/about/").content.decode())
        self.assertNotIn("top-menu-sign-in", html)
        self.assertNotIn("top-menu.js", html)

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_sign_in_is_not_repeated_in_the_footer(self) -> None:
        for path in ("/about/", "/library/"):
            with self.subTest(path=path):
                footer = self.client.get(path).content.decode().split("<footer")[1]
                self.assertNotIn("/accounts/login/", footer)


def sub_current(path: str) -> dict[str, str]:
    return {item.label: item.current for item in sub_menu(path) if item.current}


class SubMenuTests(SimpleTestCase):
    def test_parasha_pages_get_the_three_programs(self) -> None:
        for path in (
            "/parasha-study/",
            "/parasha-plus-study/sefarim/x/y/",
            "/this-week/",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    [item.label for item in sub_menu(path)],
                    ["Parasha Study", "Parasha Plus", "This Week"],
                )

    def test_the_current_program_is_marked(self) -> None:
        self.assertEqual(sub_current("/parasha-study/"), {"Parasha Study": "page"})
        self.assertEqual(
            sub_current("/parasha-study/daily/"), {"Parasha Study": "true"}
        )
        self.assertEqual(sub_current("/parasha-plus-study/"), {"Parasha Plus": "page"})
        self.assertEqual(
            sub_current("/parasha-plus-study/sefarim/haftara/shemot/"),
            {"Parasha Plus": "true"},
        )
        self.assertEqual(sub_current("/this-week/"), {"This Week": "page"})

    def test_other_pages_have_no_second_row(self) -> None:
        for path in ("/", "/tanach-study/", "/mishna-study/", "/about/", "/library/"):
            with self.subTest(path=path):
                self.assertEqual(sub_menu(path), [])


class SubMenuPageTests(TestCase):
    def test_a_parasha_page_shows_the_row_and_others_do_not(self) -> None:
        html = self.client.get("/parasha-plus-study/").content.decode()
        self.assertIn('role="navigation" aria-label="Parasha programs"', html)
        self.assertIn(
            '<a href="/parasha-plus-study/" aria-current="page">Parasha Plus</a>', html
        )
        # the top row is unchanged: Parasha is the current item there
        self.assertIn(
            '<a href="/parasha-study/" aria-current="true">Parasha</a>', menu_html(html)
        )
        about = self.client.get("/about/").content.decode()
        self.assertNotIn("top-menu-sub", about)
