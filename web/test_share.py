"""Share a pasuk as a card or link (spec 57)."""

from django.test import TestCase, override_settings

from tssite.testing import CDN_STORAGE, make_recording
from web.views.share import wrap

ON: dict[str, object] = {"SHARE_CARDS": True, **CDN_STORAGE}


@override_settings(**ON)
class ShareTests(TestCase):
    def test_landing_has_open_graph_tags_and_the_print_rule(self) -> None:
        response = self.client.get("/p/shofetim/6/12/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("s-maxage", response["Cache-Control"])
        self.assertContains(
            response,
            '<meta property="og:title" content="Judges 6:12 · שופטים ו׳:י״ב">',
            html=False,
        )
        self.assertContains(
            response,
            'property="og:image" content="https://www.tanachstudy.com/static/web/brand/share-card.png"',
        )
        self.assertContains(
            response,
            'property="og:url" content="https://www.tanachstudy.com/p/shofetim/6/12/"',
        )
        self.assertContains(response, 'src="/p/shofetim/6/12.svg"')
        self.assertContains(response, 'data-go="/tanach-study/perakim/shofetim/6/#v12"')
        text = response.content.decode()
        # D-17: the Name as ה׳ and L-RD, never written out
        self.assertGreaterEqual(text.count(" ה׳ "), 2)
        self.assertIn("The L-RD is with thee", text)
        self.assertNotIn("יְהוָה", text)
        self.assertNotIn("LORD", text)
        self.assertNotIn("Set-Cookie", response.headers)

    def test_card_svg(self) -> None:
        response = self.client.get("/p/shofetim/6/12.svg")
        self.assertEqual(response["Content-Type"], "image/svg+xml; charset=utf-8")
        svg = response.content.decode()
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn('width="1200" height="630"', svg)
        self.assertIn('direction="rtl"', svg)
        self.assertIn("ה׳", svg)
        self.assertNotIn("יְהוָה", svg)
        self.assertIn("Judges 6:12", svg)
        self.assertIn("tanachstudy.com", svg)
        self.assertIn("default-src 'none'", response["Content-Security-Policy"])

    def test_torah_goes_to_the_parasha_and_unknown_pesukim_are_404(self) -> None:
        self.assertContains(
            self.client.get("/p/bereshit/1/1/"),
            'data-go="/parasha-study/sefarim/bereshit/"',
        )
        self.assertEqual(self.client.get("/p/shofetim/6/99/").status_code, 404)
        self.assertEqual(self.client.get("/p/shofetim/99/1/").status_code, 404)
        self.assertEqual(self.client.get("/p/hogwarts/1/1/").status_code, 404)
        self.assertEqual(self.client.get("/p/shofetim/6/0.svg").status_code, 404)

    def test_perek_page_gets_the_share_script_for_everyone(self) -> None:
        make_recording(section="shofetim", section_title="Shofetim", unit="6")
        page = self.client.get("/tanach-study/perakim/shofetim/6/")
        self.assertContains(page, 'data-share-base="/p/shofetim/6/"')
        self.assertContains(page, "web/js/share.js")
        self.assertContains(page, 'data-share-from="Share from {time}"')
        text_only = self.client.get("/tanach-study/perakim/shofetim/7/")
        self.assertContains(text_only, 'data-share-base="/p/shofetim/7/"')

    def test_wrap(self) -> None:
        self.assertEqual(wrap("a b c d", 3, 5), ["a b", "c d"])
        self.assertEqual(
            wrap("one two three four five six", 9, 2), ["one two", "three…"]
        )


@override_settings(**CDN_STORAGE)
class OffTests(TestCase):
    def test_off_by_default(self) -> None:
        self.assertEqual(self.client.get("/p/shofetim/6/12/").status_code, 404)
        self.assertEqual(self.client.get("/p/shofetim/6/12.svg").status_code, 404)
        make_recording(section="shofetim", section_title="Shofetim", unit="6")
        page = self.client.get("/tanach-study/perakim/shofetim/6/")
        self.assertNotContains(page, "data-share-base")
        self.assertNotContains(page, "share.js")
