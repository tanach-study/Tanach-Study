from django.test import TestCase

from tssite.library.api import texts
from tssite.testing import make_recording


class PerekPageTests(TestCase):
    def setUp(self) -> None:
        for n in ("1", "2", "3"):
            make_recording(unit=n)

    def test_page_has_both_panels_tabs_and_steps(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertContains(response, 'id="read"')
        self.assertContains(response, 'id="listen"')
        self.assertContains(response, "data-perek-tabs")
        self.assertContains(response, 'rel="prev"')
        self.assertContains(response, 'rel="next"')
        self.assertContains(response, '<h1 class="perek-title">Perek 2</h1>')

    def test_first_perek_has_no_previous_link(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertNotContains(response, 'rel="prev"')


class PerekTextLayoutTests(TestCase):
    """The text of a perek, laid out pasuk by pasuk or as the whole perek."""

    def setUp(self) -> None:
        make_recording(unit="1")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.html = response.content.decode()

    def test_defaults_to_hebrew_pasuk_by_pasuk(self) -> None:
        # Without script the page shows the Hebrew, one pasuk to a line
        self.assertIn('data-language="heb" data-text-layout="pasuk"', self.html)

    def test_each_language_is_in_the_page_once(self) -> None:
        # Yehoshua 1 has 18 pesukim: once in the Hebrew, once in the English and
        # once as Hebrew/English rows. The whole perek reuses the same markup.
        self.assertEqual(self.html.count('class="pasuk" data-pasuk='), 36)
        self.assertEqual(self.html.count('class="pasuk-pair" data-pasuk='), 18)
        self.assertEqual(self.html.count('class="he-text"'), 36)
        for block in ("pasukim-he", "pasukim-par", "pasukim-en"):
            self.assertEqual(self.html.count(f"pasukim {block}"), 1, block)

    def test_pesukim_are_numbered_in_both_languages(self) -> None:
        self.assertIn('data-pasuk="18"><span class="pasuk-num">י״ח</span>', self.html)
        self.assertIn('data-pasuk="18"><span class="pasuk-num">18</span>', self.html)
        self.assertIn('<div class="pasukim pasukim-he" lang="he" dir="rtl">', self.html)

    def test_text_is_the_real_perek(self) -> None:
        book = texts.load_text_file("tanach", "neviim_rishonim")["yehoshua"]
        self.assertIn(book.hebrew[0][0], self.html)
        self.assertIn(book.english[0][17], self.html)
        self.assertIn("Now it came to pass after the death of Moses", self.html)

    def test_layout_switch_offers_both_layouts(self) -> None:
        self.assertIn(
            '<input type="radio" name="text-layout" value="pasuk" '
            'data-pref="layout" checked>',
            self.html,
        )
        self.assertIn(
            '<input type="radio" name="text-layout" value="perek" data-pref="layout">',
            self.html,
        )
        self.assertIn("web/css/perek-text.css", self.html)

    def test_parasha_page_has_no_layout_switch(self) -> None:
        # The switch is the Tanach perek page's; the shared toolbar leaves it out
        make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="noah",
            unit_title="Noach",
            part="1",
        )
        response = self.client.get("/parasha-study/perakim/bereshit/noah/")
        self.assertContains(response, "data-text-toolbar")
        self.assertNotContains(response, 'name="text-layout"')
