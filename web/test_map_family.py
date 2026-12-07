"""The map and the family chart on the perek page (spec 44)."""

import re
from pathlib import Path

from django.test import TestCase, override_settings

from tssite.images.api import import_places
from tssite.testing import make_recording

DATA = (
    Path(__file__).parent.parent
    / "tssite"
    / "images"
    / "test_data"
    / "openbible_ancient_subset.jsonl"
)
JOSHUA_15 = "/tanach-study/perakim/yehoshua/15/"
RUTH_4 = "/tanach-study/perakim/ruth/4/"
MAP = {"PLACES_MAP_ENABLED": True}
FAMILY = {"FAMILY_CHARTS_ENABLED": True}


class MapAndFamilyTests(TestCase):
    def setUp(self) -> None:
        make_recording(section="yehoshua", section_title="Yehoshua", unit="15")
        make_recording(
            division="ketuvim", section="ruth", section_title="Rut", unit="4"
        )
        make_recording(
            division="tere_assar", section="yoel", section_title="Yoel", unit="4"
        )
        make_recording(section="shofetim", section_title="Shofetim", unit="6")
        import_places(DATA)

    def test_everything_is_off_by_default(self) -> None:
        for url in (JOSHUA_15, RUTH_4):
            response = self.client.get(url)
            self.assertNotContains(response, 'id="map"')
            self.assertNotContains(response, 'id="family"')
            self.assertNotContains(response, "map.css")

    @override_settings(**MAP)
    def test_the_map_shows_with_its_credit_and_a_list_of_the_places(self) -> None:
        response = self.client.get(JOSHUA_15)
        self.assertContains(response, 'id="map"')
        self.assertContains(response, "<svg")
        self.assertContains(response, "Place data: OpenBible.info, CC BY 4.0")
        self.assertContains(response, "https://www.openbible.info/")
        self.assertContains(response, "https://creativecommons.org/licenses/by/4.0/")
        self.assertContains(response, 'class="map-legend"')
        self.assertContains(response, "location uncertain")
        self.assertContains(response, "web/css/map.css")
        self.assertNotContains(response, 'id="family"')

    @override_settings(**MAP)
    def test_the_map_needs_no_script_and_no_outside_host(self) -> None:
        html = self.client.get(JOSHUA_15).content.decode()
        section = html[
            html.index('id="map"') : html.index("</section>", html.index('id="map"'))
        ]
        self.assertNotIn("<script", section)
        self.assertNotIn("<img", section)
        hosts = set(re.findall(r"https?://([^/\"']+)", section))
        self.assertLessEqual(hosts, {"www.openbible.info", "creativecommons.org"})

    @override_settings(**MAP)
    def test_the_picture_fits_a_phone_and_every_place_has_a_text_name(self) -> None:
        html = self.client.get(JOSHUA_15).content.decode()
        self.assertIn('class="map-svg"', html)
        self.assertIn('role="img"', html)
        self.assertIn("preserveAspectRatio", html)
        css = (Path(__file__).parent / "static" / "web" / "css" / "map.css").read_text()
        self.assertRegex(css, r"\.map-svg \{[^}]*width: 100%")
        self.assertEqual(html.count('class="map-dot"'), html.count("<li value="))

    @override_settings(**MAP)
    def test_a_perek_with_no_places_has_no_map(self) -> None:
        make_recording(section="yehoshua", section_title="Yehoshua", unit="14")
        self.assertNotContains(
            self.client.get("/tanach-study/perakim/yehoshua/14/"), 'id="map"'
        )

    @override_settings(**MAP)
    def test_joel_uses_the_hebrew_perek_numbers(self) -> None:
        # Joel 3:12 in the English Bible is Joel 4:12; the map belongs on perek 4
        response = self.client.get("/tanach-study/perakim/yoel/4/")
        self.assertContains(response, 'id="map"')

    @override_settings(**MAP)
    def test_the_page_is_the_same_for_every_visitor(self) -> None:
        anonymous = self.client.get(JOSHUA_15).content
        from django.contrib.auth.models import User

        User.objects.create_user("s", "s@example.com", "pw", is_staff=True)
        self.client.login(username="s", password="pw")
        self.assertEqual(self.client.get(JOSHUA_15).content, anonymous)

    @override_settings(**FAMILY)
    def test_the_family_chart_shows_as_a_picture_and_a_list(self) -> None:
        response = self.client.get(RUTH_4)
        self.assertContains(response, 'id="family"')
        self.assertContains(response, 'class="family-svg"')
        self.assertContains(response, "פֶּרֶץ")
        self.assertContains(response, "Peretz")
        self.assertContains(response, "The same chart, as a list")
        self.assertContains(response, "Called Salmah in 4:20")
        self.assertNotContains(response, 'id="map"')

    @override_settings(**FAMILY)
    def test_a_perek_without_a_chart_has_none(self) -> None:
        self.assertNotContains(self.client.get(JOSHUA_15), 'id="family"')
