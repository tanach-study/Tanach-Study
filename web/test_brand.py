import json
import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import TestCase

from web import brand

CSS = Path(__file__).parent / "static" / "web" / "css"
TEMPLATES = Path(__file__).parent / "templates"

# A study page (web/base.html) and a marketing page (marketing/base.html)
STUDY_PAGE = "/yerushalmi/"
MARKETING_PAGE = "/about/"

# Stylesheets that are not ours to theme: the Materialize build, the icon font,
# the Hebrew text faces, and the perek page's own palette.
NOT_THEMED = {"materialize.min.css", "icons.css", "text.css", "perek.css", "brand.css"}


def tokens() -> dict[str, str]:
    """The custom properties brand.css declares, by name."""
    css = (CSS / "brand.css").read_text()
    return dict(re.findall(r"(--ts-[\w-]+):\s*([^;]+);", css))


def font_families(stack: str) -> list[str]:
    return [f.strip().strip('"') for f in stack.split(",")]


class BrandTokensTests(TestCase):
    def test_theme_colour_is_the_primary_token(self) -> None:
        self.assertEqual(tokens()["--ts-primary"].lower(), brand.THEME_COLOR.lower())

    def test_primary_rgb_is_the_primary_colour(self) -> None:
        hex_colour = tokens()["--ts-primary"].lstrip("#")
        rgb = ", ".join(str(int(hex_colour[i : i + 2], 16)) for i in (0, 2, 4))
        self.assertEqual(tokens()["--ts-primary-rgb"], rgb)

    def test_program_tokens_default_to_the_primary(self) -> None:
        self.assertEqual(tokens()["--ts-program"], "var(--ts-primary)")
        self.assertEqual(tokens()["--ts-program-rgb"], "var(--ts-primary-rgb)")

    def test_the_font_stylesheet_loads_every_brand_family(self) -> None:
        loaded = {
            name.replace("+", " ")
            for name in re.findall(r"family=([^:&]+)", brand.FONTS_URL)
        }
        for token in ("--ts-font-body", "--ts-font-heading", "--ts-font-ui"):
            with self.subTest(token=token):
                self.assertIn(font_families(tokens()[token])[0], loaded)

    def test_other_stylesheets_use_the_tokens_not_their_own_brand_values(self) -> None:
        families = {
            family
            for name, value in tokens().items()
            if name.startswith("--ts-font-")
            for family in font_families(value)
            if family not in {"sans-serif", "serif"}
        }
        colours = {
            tokens()[name].lower()
            for name in (
                "--ts-primary",
                "--ts-primary-strong",
                "--ts-navy",
                "--ts-accent",
            )
        }
        for sheet in sorted(CSS.glob("*.css")):
            if sheet.name in NOT_THEMED:
                continue
            css = sheet.read_text()
            with self.subTest(sheet=sheet.name):
                for family in families:
                    self.assertNotIn(family, css)
                for colour in colours:
                    self.assertNotIn(colour, css.lower())

    def test_no_template_loads_brand_fonts_or_icons_itself(self) -> None:
        for template in sorted(TEMPLATES.rglob("*.html")):
            if template.name == "brand_head.html":
                continue
            html = template.read_text()
            with self.subTest(template=str(template.relative_to(TEMPLATES))):
                self.assertNotRegex(html, r"fonts\.googleapis\.com/css2")
                self.assertNotRegex(html, r'rel="(icon|apple-touch-icon)"')
                self.assertNotIn('name="theme-color"', html)


class BrandPagesTests(TestCase):
    def test_both_base_templates_carry_the_brand_head_first(self) -> None:
        for path in (STUDY_PAGE, MARKETING_PAGE):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                self.assertIn(
                    f'<meta name="theme-color" content="{brand.THEME_COLOR}">', html
                )
                for icon in brand.FAVICONS:
                    self.assertIn(f'<link rel="icon" href="{icon.url}"', html)
                self.assertIn(
                    f'rel="apple-touch-icon" sizes="192x192" href="{brand.APPLE_TOUCH_ICON.url}"',
                    html,
                )
                self.assertIn(brand.FONTS_URL.replace("&", "&amp;"), html)
                # The tokens load before any stylesheet that uses them
                sheets = re.findall(r'href="[^"]*/web/css/([\w.-]+\.css)"', html)
                self.assertEqual(sheets[0], "brand.css")

    def test_both_headers_show_the_one_logo(self) -> None:
        for path in (STUDY_PAGE, MARKETING_PAGE):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                logos = re.findall(
                    r'<img class="ts-logo[^"]*" src="([^"]+)" alt="([^"]+)"', html
                )
                self.assertEqual(logos, [(brand.cdn_url(brand.LOGO), brand.LOGO_ALT)])

    def test_manifest_uses_the_brand(self) -> None:
        manifest = json.loads(self.client.get("/manifest.webmanifest").content)
        self.assertEqual(manifest["theme_color"], brand.THEME_COLOR)
        self.assertEqual(manifest["background_color"], brand.MANIFEST_BACKGROUND)
        self.assertEqual(
            [(i["src"], i["sizes"], i["purpose"]) for i in manifest["icons"]],
            [(i.url, i.sizes, i.purpose) for i in brand.MANIFEST_ICONS],
        )

    def test_static_icons_exist(self) -> None:
        for icon in (*brand.FAVICONS, brand.APPLE_TOUCH_ICON, *brand.MANIFEST_ICONS):
            if icon.path.startswith("web/"):
                with self.subTest(icon=icon.path):
                    self.assertIsNotNone(finders.find(icon.path))
