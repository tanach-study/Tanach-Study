"""The top menu: five words on every public page, the same for every visitor."""

import re

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from web.views.menu import MY_LEARNING_URL, top_menu

FIVE = ["Today", "Tanach", "Parasha", "Library", "My Learning"]


def menu_html(html: str) -> str:
    return html.split('<header class="top-menu">')[1].split("</header>")[0]


def current(path: str) -> dict[str, str]:
    return {item.label: item.current for item in top_menu(path) if item.current}


class TopMenuTests(SimpleTestCase):
    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_five_words_in_order(self) -> None:
        self.assertEqual([item.label for item in top_menu("/")], FIVE)

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_my_learning_is_left_out_while_sign_in_is_off(self) -> None:
        # /accounts/ is a 404 until Google sign-in is configured
        self.assertEqual([item.label for item in top_menu("/")], FIVE[:4])

    @override_settings(GOOGLE_LOGIN_ENABLED=True)
    def test_the_page_itself_is_current_as_page(self) -> None:
        self.assertEqual(current("/"), {"Today": "page"})
        self.assertEqual(current("/tanach-study/"), {"Tanach": "page"})
        self.assertEqual(current("/parasha-study/"), {"Parasha": "page"})
        self.assertEqual(current("/library/"), {"Library": "page"})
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
            "/teachers/": "Library",
            "/mishna-study/parts/": "Library",
            "/emunah-study/": "Library",
            "/accounts/profile/": "My Learning",
        }
        for path, label in cases.items():
            with self.subTest(path=path):
                self.assertEqual(current(path), {label: "true"})

    def test_pages_outside_the_five_mark_nothing(self) -> None:
        for path in ("/about/", "/contact/", "/donate/", "/nowhere/"):
            with self.subTest(path=path):
                self.assertEqual(current(path), {})

    def test_today_is_only_the_home_page(self) -> None:
        # "/" is a prefix of every address; it must not mark Today everywhere
        self.assertNotIn("Today", current("/about/"))


class TopMenuPageTests(TestCase):
    def test_both_layouts_carry_the_same_menu(self) -> None:
        # /about/ is a marketing page, /yerushalmi/ a study page (Materialize)
        menus = {
            path: menu_html(self.client.get(path).content.decode())
            for path in ("/about/", "/yerushalmi/")
        }
        for path, html in menus.items():
            with self.subTest(path=path):
                labels = re.findall(r'<a href="[^"]*"[^>]*>([^<]+)</a>', html)
                self.assertEqual(labels, FIVE[:4])
                self.assertIn('role="navigation" aria-label="Main"', html)
                self.assertIn('alt="Tanach Study home"', html)

    def test_current_item_is_marked_in_the_page(self) -> None:
        html = menu_html(self.client.get("/yerushalmi/").content.decode())
        self.assertIn('<a href="/library/" aria-current="true">Library</a>', html)
        self.assertEqual(html.count("aria-current"), 1)

    def test_old_menu_items_are_in_the_footer(self) -> None:
        for path in ("/about/", "/yerushalmi/"):
            footer = self.client.get(path).content.decode().split("<footer")[1]
            for url in ("/about/", "/signup/", "/events/", "/donate/", "/contact/"):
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


@override_settings(GOOGLE_LOGIN_ENABLED=True)
class FooterSignInTests(TestCase):
    def test_both_footers_have_sign_in_while_it_is_on(self) -> None:
        for path in ("/about/", "/yerushalmi/"):
            with self.subTest(path=path):
                footer = self.client.get(path).content.decode().split("<footer")[1]
                self.assertIn('href="/accounts/login/"', footer)
