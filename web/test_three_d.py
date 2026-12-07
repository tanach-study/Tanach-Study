"""3D: the Mishkan and Mikdash links and the 3D models in See it (spec 45)."""

import re
from pathlib import Path

from django.test import TestCase, override_settings

from tssite.content.api import (
    ExternalResource,
    three_d_links,
    three_d_parasha_links,
)
from tssite.management.commands.seed_external_resources import RESOURCES
from tssite.testing import make_image, make_recording, make_use

ON = {
    "THREE_D_ENABLED": True,
    "SEE_IT_ENABLED": True,
    "LOCAL_CDN_ROOT": "",
    "CDN_BASE_URL": "https://cdn.example.com",
}
UID = "4fdb2b2cb9e14f12ac7c11f385ce0104"
PEREK = "/tanach-study/perakim/{}/{}/"
PARASHA = "/parasha-study/perakim/shemot/{}/"


def further(html: str) -> str:
    if 'id="further"' not in html:
        return ""
    start = html.index('id="further"')
    end = re.search(r"</(?:section|details)>", html[start:])
    assert end is not None
    return html[start : start + end.end()]


class LinkTests(TestCase):
    def setUp(self) -> None:
        for division, section, unit in (
            ("neviim_rishonim", "melachim1", "6"),
            ("neviim_rishonim", "melachim1", "8"),
            ("neviim_aharonim", "yehezkel", "40"),
            ("neviim_rishonim", "shofetim", "6"),
        ):
            make_recording(division=division, section=section, unit=unit)
        for parasha in ("teruma", "ki-tisa", "yitro", "pekude"):
            make_recording(
                division="torah",
                segment="parasha",
                section="shemot",
                unit=parasha,
                series="parasha",
            )

    def test_the_links_are_on_the_right_pages_only(self) -> None:
        self.assertEqual(
            [link.resource for link in three_d_parasha_links("shemot", "teruma")],
            ["virtual-mishkan", "playtime613"],
        )
        for parasha in ("teruma", "tetzave", "ki-tisa", "vayakhel", "pekude"):
            self.assertTrue(three_d_parasha_links("shemot", parasha), parasha)
        for sefer, parasha in (
            ("shemot", "yitro"),
            ("shemot", "mishpatim"),
            ("vayikra", "teruma"),
            ("bereshit", "bereshit"),
        ):
            self.assertEqual(three_d_parasha_links(sefer, parasha), [])
        self.assertEqual(
            [link.resource for link in three_d_links("melachim1", 6)], ["bethhamikdach"]
        )
        self.assertEqual(
            [link.resource for link in three_d_links("melachim1", 7)], ["bethhamikdach"]
        )
        for perek in range(40, 49):
            self.assertTrue(three_d_links("yehezkel", perek), perek)
        for sefer, perek in (
            ("melachim1", 5),
            ("melachim1", 8),
            ("yehezkel", 39),
            ("yehezkel", 49),
            ("shofetim", 6),
            ("shemot", 25),
        ):
            with self.subTest(sefer, perek=perek):
                self.assertEqual(three_d_links(sefer, perek), [])

    @override_settings(THREE_D_ENABLED=False)
    def test_nothing_shows_while_the_flag_is_off(self) -> None:
        for url in (
            PARASHA.format("teruma"),
            PEREK.format("melachim1", 6),
            PEREK.format("yehezkel", 40),
        ):
            html = self.client.get(url).content.decode()
            self.assertNotIn("VirtualMishkan", html)
            self.assertNotIn("bethhamikdach.com", html)

    @override_settings(THREE_D_ENABLED=True)
    def test_terumah_melachim_6_and_yechezkel_40_show_their_links(self) -> None:
        response = self.client.get(PARASHA.format("teruma"))
        self.assertEqual(response.status_code, 200)
        mishkan = further(response.content.decode())
        self.assertIn("See the Mishkan in 3D", mishkan)
        self.assertIn(
            'href="https://alhatorah.org/Parashat_Terumah/VirtualMishkan"', mishkan
        )
        self.assertNotIn("bethhamikdach.com", mishkan)
        for sefer, perek in (("melachim1", 6), ("yehezkel", 40)):
            section = further(
                self.client.get(PEREK.format(sefer, perek)).content.decode()
            )
            self.assertIn('href="https://bethhamikdach.com/"', section)
            self.assertIn("Walk through the Beit HaMikdash in 3D", section)
        for url in (PEREK.format("shofetim", 6), PEREK.format("melachim1", 8)):
            self.assertNotIn("3D", further(self.client.get(url).content.decode()))
        yitro = self.client.get(PARASHA.format("yitro")).content.decode()
        self.assertNotIn("Mishkan in 3D", yitro)

    @override_settings(THREE_D_ENABLED=True)
    def test_every_3d_link_goes_out_in_a_new_tab_with_noopener_and_no_frame(
        self,
    ) -> None:
        section = further(self.client.get(PARASHA.format("teruma")).content.decode())
        self.assertNotIn("<iframe", section)
        self.assertEqual(
            section.count('target="_blank"'), section.count('rel="noopener"')
        )
        self.assertEqual(section.count('target="_blank"'), 2)

    def test_the_three_resources_are_seeded_link_only(self) -> None:
        keys = {row[0]: row for row in RESOURCES}
        for key in ("virtual-mishkan", "bethhamikdach", "playtime613"):
            self.assertIn(key, keys)
            self.assertTrue(keys[key][2].startswith("https://"))

    @override_settings(THREE_D_ENABLED=True)
    def test_a_resource_with_no_permission_is_not_linked(self) -> None:
        ExternalResource.objects.create(
            key="bethhamikdach",
            name="x",
            site="https://bethhamikdach.com/",
            permission=ExternalResource.Permission.NONE,
        )
        ExternalResource.objects.create(
            key="virtual-mishkan",
            name="y",
            site="https://alhatorah.org/",
            permission=ExternalResource.Permission.NONE,
        )
        section = further(
            self.client.get(PEREK.format("melachim1", 6)).content.decode()
        )
        self.assertNotIn("bethhamikdach.com", section)
        self.assertNotIn(
            "VirtualMishkan",
            self.client.get(PARASHA.format("teruma")).content.decode(),
        )


@override_settings(**ON)
class ModelTests(TestCase):
    def setUp(self) -> None:
        self.book = make_recording(section="shofetim", unit="6").part.unit.book
        self.model = make_image(
            "winepress-3d",
            cdn_key=f"sketchfab:{UID}",
            kind="3d-still",
            licence="CC0",
            licence_url="https://creativecommons.org/publicdomain/zero/1.0/",
            author="danielpett",
            title_en="A winepress, turned around",
            source_name="Sketchfab",
            source_url=f"https://sketchfab.com/3d-models/x-{UID}",
        )
        make_use(self.model, self.book, 6, 11, why="Gideon threshes in a winepress.")

    def page(self) -> str:
        return self.client.get(PEREK.format("shofetim", 6)).content.decode()

    def test_the_model_shows_as_a_poster_with_a_button_and_its_credit(self) -> None:
        html = self.page()
        self.assertIn("Turn it around &middot; 3D", html)
        self.assertIn("data-see-it-3d-load", html)
        self.assertIn(
            f'data-see-it-3d="https://sketchfab.com/models/{UID}/embed?dnt=1"', html
        )
        self.assertIn(
            "https://cdn.example.com/assets/images/test/thumbs/winepress-3d.jpg", html
        )
        self.assertIn("danielpett", html)
        self.assertIn(">CC0 1.0</a>", html)
        self.assertIn("on Sketchfab</a>", html)
        self.assertIn(f"https://sketchfab.com/3d-models/x-{UID}", html)

    def test_nothing_from_sketchfab_loads_before_a_tap(self) -> None:
        html = self.page()
        self.assertNotIn("<iframe", html)
        self.assertNotRegex(html, r"<script[^>]+sketchfab")
        self.assertNotRegex(html, r"<(?:img|link|source)[^>]+sketchfab")
        # the viewer exists only in the click handler of see-it.js
        js = (Path(__file__).parent / "static/web/js/see-it.js").read_text()
        self.assertEqual(js.count('createElement("iframe")'), 1)
        self.assertIn("data-see-it-3d-load", js)
        self.assertIn('indexOf("https://sketchfab.com/models/") !== 0', js)

    def test_the_model_is_not_a_lightbox_item(self) -> None:
        make_use(make_image("photo"), self.book, 6, 12)
        html = self.page()
        self.assertEqual(html.count("data-see-it-open="), 1)
        self.assertNotIn('data-see-it-verse="11"', html)

    @override_settings(THREE_D_ENABLED=False)
    def test_the_model_is_hidden_while_the_flag_is_off(self) -> None:
        self.assertNotIn("data-see-it-3d", self.page())

    def test_the_credits_page_lists_it_when_on_and_not_when_off(self) -> None:
        self.assertIn(
            "A winepress, turned around",
            self.client.get("/credits/images/").content.decode(),
        )
        with override_settings(THREE_D_ENABLED=False):
            self.assertNotIn(
                "A winepress, turned around",
                self.client.get("/credits/images/").content.decode(),
            )

    def test_the_page_is_the_same_for_everyone(self) -> None:
        from django.contrib.auth.models import User

        anonymous = self.client.get(PEREK.format("shofetim", 6)).content
        User.objects.create_user("s", "s@example.com", "pw", is_staff=True)
        self.client.login(username="s", password="pw")
        self.assertEqual(
            self.client.get(PEREK.format("shofetim", 6)).content, anonymous
        )


class CspTests(TestCase):
    def test_the_report_only_policy_lists_sketchfab_for_frames_and_nothing_else_does(
        self,
    ) -> None:
        response = self.client.get("/tanach-study/perakim/shofetim/6/")
        report = response["Content-Security-Policy-Report-Only"]
        frames = next(d for d in report.split("; ") if d.startswith("frame-src"))
        self.assertIn("https://sketchfab.com", frames)
        self.assertNotIn("sketchfab", response["Content-Security-Policy"])
        self.assertNotRegex(re.sub(r"frame-src[^;]*", "", report), "sketchfab")
