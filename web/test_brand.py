"""Slice 09: the brand refresh (the ת logo package, colors, Parasha Plus)."""

import json
import struct
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.testing import CDN_STORAGE, make_recording

BRAND_COLORS = {
    "--ts-teal": "#00748d",
    "--ts-gold": "#b8893b",
    "--ts-spark": "#f4d58a",
    "--ts-cream": "#f6efe0",
    "--ts-ink": "#2b2118",
}


def _static(name: str) -> Path:
    found = finders.find(name)
    assert isinstance(found, str), name
    return Path(found)


def _static_root_file(name: str) -> str:
    return (Path(settings.BASE_DIR) / name).read_text()


def _png_size(path: Path) -> str:
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n", path
    width, height = struct.unpack(">II", header[16:24])
    return f"{width}x{height}"


class BrandFilesTests(SimpleTestCase):
    def test_brand_css_defines_the_colors(self) -> None:
        css = _static("web/css/brand.css").read_text()
        for name, value in BRAND_COLORS.items():
            with self.subTest(color=name):
                self.assertIn(f"{name}: {value};", css)

    def test_the_old_blue_is_gone(self) -> None:
        for name in (
            "web/css/site.css",
            "web/css/learner.css",
            "web/css/marketing.css",
        ):
            with self.subTest(css=name):
                self.assertNotIn("009fc1", _static(name).read_text().lower())

    def test_manifest_icons_are_the_logo_package(self) -> None:
        response = self.client.get("/manifest.webmanifest")
        data = json.loads(response.content)
        self.assertEqual(data["theme_color"], "#00748d")
        self.assertEqual(data["background_color"], "#f6efe0")
        purposes = {(icon["sizes"], icon["purpose"]) for icon in data["icons"]}
        self.assertEqual(
            purposes,
            {
                ("192x192", "any"),
                ("512x512", "any"),
                ("192x192", "maskable"),
                ("512x512", "maskable"),
            },
        )
        for icon in data["icons"]:
            path = _static(icon["src"].removeprefix("/static/"))
            with self.subTest(icon=path.name):
                self.assertTrue(path.name.startswith(("android-chrome", "maskable")))
                self.assertEqual(_png_size(path), icon["sizes"])

    def test_favicons_and_logos_exist(self) -> None:
        for name in (
            "favicon.ico",
            "favicon.svg",
            "apple-touch-icon.png",
            "logo-horizontal.svg",
            "icon.svg",
            "divisions/parashaplus.svg",
        ):
            with self.subTest(file=name):
                self.assertIsNotNone(finders.find(f"web/brand/{name}"))
        self.assertEqual(
            _png_size(_static("web/brand/apple-touch-icon.png")), "180x180"
        )
        self.assertIsNone(finders.find("web/icons/icon-192x192.png"))

    def test_every_brand_logo_of_the_pages_exists(self) -> None:
        pages = json.loads(_static_root_file("web/data/marketing/pages.json"))
        logos = {
            block["brand_logo"]
            for page in pages.values()
            for block in page.get("blocks", [])
            if block.get("brand_logo")
        }
        self.assertGreaterEqual(len(logos), 9)
        for logo in logos:
            with self.subTest(logo=logo):
                self.assertIsNotNone(finders.find(logo))


@override_settings(**CDN_STORAGE)
class BrandPagesTests(TestCase):
    def assert_branded(self, path: str) -> None:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<meta name="theme-color" content="#00748d">')
        self.assertContains(response, "/static/web/brand/favicon.svg")
        self.assertContains(response, "/static/web/brand/apple-touch-icon.png")
        self.assertContains(response, "/static/web/css/brand.css")
        self.assertContains(response, "/static/web/brand/logo-horizontal.svg")
        body = response.content.decode().split("<body")[1]
        # The header is what follows the top bar (the front door)
        header = body.split("</nav>", 1)[1].split("</header>")[0].split("</nav>")[0]
        self.assertIn("/static/web/brand/logo-horizontal.svg", header)
        self.assertNotIn("Tanach-Study-Logo-CLEAN.png", header)
        self.assertNotIn("assets/images/logo.png", header)

    def test_marketing_pages(self) -> None:
        self.assert_branded("/")
        self.assert_branded("/about/")

    def test_study_pages(self) -> None:
        make_recording(unit="1", section="yehoshua", section_title="Yehoshua")
        self.assert_branded("/tanach-study/perakim/yehoshua/1/")

    def test_home_page_shows_the_new_logo_not_the_old_animation(self) -> None:
        response = self.client.get("/")
        self.assertContains(response, 'class="brand-logo"')
        self.assertNotContains(response, "logo-draw")

    def test_parasha_plus_has_no_study_in_its_name(self) -> None:
        response = self.client.get("/parasha-plus-study/")
        self.assertContains(response, "<title>Parasha Plus — Tanach Study</title>")
        self.assertContains(response, "/static/web/brand/divisions/parashaplus.svg")
        self.assertNotContains(response, "Parasha Plus Study")
        self.assertNotContains(response, "Parasha Study Plus")


class FaviconTests(TestCase):
    def test_the_well_known_favicon_points_at_the_brand_icon(self) -> None:
        """Browsers (and the admin) ask for /favicon.ico; that used to 404 in dev."""
        response = self.client.get("/favicon.ico")
        self.assertIn(response.status_code, (200, 301, 302))
        if response.status_code in (301, 302):
            self.assertIn("/static/web/brand/favicon.ico", response["Location"])
        # and /admin/ itself is no longer missing a favicon at that address
        admin = self.client.get("/admin/login/")
        self.assertEqual(admin.status_code, 200)
