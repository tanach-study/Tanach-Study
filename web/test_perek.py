"""Slice 08: the perek page for launch (text-only perakim, Hebrew name,
Sefaria, ?part=)."""

from django.test import SimpleTestCase, TestCase, override_settings

from tssite.library.api import sefaria_url
from tssite.testing import CDN_STORAGE, make_recording

SPIES = "And Joshua the son of Nun sent out of Shittim two spies"


class SefariaTests(SimpleTestCase):
    def test_links(self) -> None:
        self.assertEqual(
            sefaria_url("yehoshua", "2"), "https://www.sefaria.org/Joshua.2?lang=bi"
        )
        self.assertEqual(
            sefaria_url("shemuel1", "3"), "https://www.sefaria.org/I_Samuel.3?lang=bi"
        )
        self.assertEqual(
            sefaria_url("shir-hashirim", "1"),
            "https://www.sefaria.org/Song_of_Songs.1?lang=bi",
        )
        self.assertIsNone(sefaria_url("unknown", "1"))
        self.assertIsNone(sefaria_url("yehoshua", "intro"))


@override_settings(**CDN_STORAGE)
class PerekPageTests(TestCase):
    def setUp(self) -> None:
        make_recording(unit="1", section="yehoshua", section_title="Yehoshua")

    def test_a_perek_with_a_class(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "Sefer Yehoshua Perek 1")
        self.assertContains(response, "יהושע א׳")
        self.assertContains(response, "https://www.sefaria.org/Joshua.1?lang=bi")
        self.assertContains(response, "data-learned ")
        self.assertNotContains(response, "coming soon")

    def test_a_perek_without_a_class_shows_its_text(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("public", response["Cache-Control"])
        self.assertContains(response, "Sefer Yehoshua Perek 2")
        self.assertContains(response, "יהושע ב׳")
        self.assertContains(response, "The class on this perek is coming soon")
        self.assertContains(response, SPIES)
        self.assertContains(response, "https://www.sefaria.org/Joshua.2?lang=bi")
        self.assertNotContains(response, "<audio")
        self.assertNotContains(response, "data-learned")
        self.assertContains(response, 'href="/tanach-study/perakim/yehoshua/1/"')
        self.assertContains(response, 'href="/tanach-study/perakim/yehoshua/3/"')

    def test_a_sefer_with_no_classes_at_all(self) -> None:
        response = self.client.get("/tanach-study/perakim/ruth/4/")
        self.assertContains(response, "Sefer Ruth Perek 4")
        self.assertContains(response, "רות ד׳")
        self.assertNotContains(response, "Next Perek")

    def test_anything_else_is_still_a_404(self) -> None:
        for path in (
            "/tanach-study/perakim/yehoshua/25/",
            "/tanach-study/perakim/yehoshua/0/",
            "/tanach-study/perakim/yehoshua/abc/",
            "/tanach-study/perakim/not-a-sefer/1/",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_part_tabs_can_be_picked_from_the_address(self) -> None:
        make_recording(unit="5", part="a")
        make_recording(unit="5", part="b")
        response = self.client.get("/tanach-study/perakim/yehoshua/5/")
        self.assertContains(response, 'data-part-name="a"')
        self.assertContains(response, 'data-part-name="b"')
