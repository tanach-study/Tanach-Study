"""Spec 42 gaps: the eye beside a pasuk, `srcset`, and "More pictures elsewhere"."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils.html import escape

from tssite.images.api import PICTURE_SOURCES
from tssite.library.api import Book
from tssite.testing import CDN_STORAGE, make_image, make_recording, make_use

PEREK = "/tanach-study/perakim/shofetim/6/"
ON = {
    "SEE_IT_ENABLED": True,
    "LOCAL_CDN_ROOT": "",
    "CDN_BASE_URL": "https://cdn.example.com",
}


@override_settings(**CDN_STORAGE, **ON)
class EyeTests(TestCase):
    def setUp(self) -> None:
        self.book: Book = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        ).part.unit.book
        make_use(make_image("one"), self.book, 6, 11, caption_en="A winepress")
        make_use(
            make_image("two"), self.book, 6, 37, 38, caption_en="A threshing floor"
        )

    def test_only_the_pesukim_with_pictures_get_an_eye(self) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertIn('data-see-it-verse="11"', html)
        self.assertIn('data-see-it-verse="37"', html)
        self.assertIn('data-see-it-verse="38"', html)
        self.assertNotIn('data-see-it-verse="12"', html)

    def test_the_eye_is_a_link_with_a_name_to_the_strip(self) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertIn('href="#see-it-11"', html)
        self.assertIn('aria-label="See pictures for verse 11"', html)

    def test_a_perek_without_pictures_has_no_eye_and_no_panel(self) -> None:
        html = self.client.get("/tanach-study/perakim/shofetim/7/").content.decode()
        self.assertNotIn("data-see-it-verse", html)
        self.assertNotIn('id="see-it"', html)
        self.assertNotIn("More pictures elsewhere", html)

    @override_settings(SEE_IT_ENABLED=False)
    def test_nothing_shows_while_see_it_is_off(self) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertNotIn("data-see-it-verse", html)
        self.assertNotIn("see-it.css", html)

    def test_the_page_is_the_same_for_every_visitor(self) -> None:
        anonymous = self.client.get(PEREK).content
        self.client.force_login(
            User.objects.create_user("u", password="p", is_staff=True)
        )
        self.assertEqual(self.client.get(PEREK).content, anonymous)


@override_settings(**CDN_STORAGE, **ON)
class ElsewhereTests(TestCase):
    def setUp(self) -> None:
        book = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        ).part.unit.book
        make_use(make_image("one"), book, 6, 11)

    def test_the_outside_sources_are_credited_links_with_the_paid_one_marked(
        self,
    ) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertIn("More pictures elsewhere", html)
        for source in PICTURE_SOURCES:
            self.assertIn(f'href="{source.url}"', html)
            self.assertIn(escape(source.name), html)
        self.assertEqual(html.count("(paid)"), 1)

    def test_outside_links_open_in_a_new_tab_safely(self) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertIn('target="_blank" rel="noopener"', html)

    def test_the_sources_are_all_https_and_only_bibleplaces_is_paid(self) -> None:
        self.assertTrue(all(s.url.startswith("https://") for s in PICTURE_SOURCES))
        self.assertEqual([s.key for s in PICTURE_SOURCES if s.paid], ["bibleplaces"])

    def test_pictures_get_a_srcset_of_the_thumbnail_and_the_full_file(self) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertIn(
            'srcset="https://cdn.example.com/assets/images/test/thumbs/one.jpg 480w, ',
            html,
        )
        self.assertIn(" 1600w", html)
