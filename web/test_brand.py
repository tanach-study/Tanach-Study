import json
import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase

from web import brand

CSS = Path(__file__).parent / "static" / "web" / "css"
TEMPLATES = Path(__file__).parent / "templates"

# A study page (web/base.html) and a marketing page (marketing/base.html)
STUDY_PAGE = "/yerushalmi/"
MARKETING_PAGE = "/about/"

# Stylesheets that are not ours to theme: the Materialize build, the icon font,
# the perek page's own palette (perek.css, perek-text.css), and the tokens.
NOT_THEMED = {
    "materialize.min.css",
    "icons.css",
    "perek.css",
    "perek-text.css",
    "brand.css",
}

# The brand guide's palette, by token (docs/design/brand-guide.md)
PALETTE = {
    "--ts-teal": "#00748d",
    "--ts-ink": "#2b2118",
    "--ts-cream": "#f6efe0",
    "--ts-gold": "#b8893b",
    "--ts-spark": "#f4d58a",
    "--ts-bright-teal": "#009fc1",
    "--ts-card": "#fbf7ec",
    "--ts-charcoal": "#414041",
    "--ts-night": "#15120f",
    "--ts-dark-card": "#2a241e",
    "--ts-line": "#e3d8c2",
}


def tokens() -> dict[str, str]:
    """The custom properties brand.css declares, by name."""
    css = re.sub(r"/\*.*?\*/", "", (CSS / "brand.css").read_text(), flags=re.S)
    return dict(re.findall(r"(--ts-[\w-]+):\s*([^;]+);", css))


def resolve(name: str) -> str:
    """A token's value, following var() references."""
    value = tokens()[name].strip()
    while match := re.fullmatch(r"var\((--ts-[\w-]+)\)", value):
        value = tokens()[match.group(1)].strip()
    return value


def font_families(stack: str) -> list[str]:
    return [f.strip().strip('"') for f in stack.split(",")]


class BrandTokensTests(TestCase):
    def test_the_palette_is_the_brand_guides(self) -> None:
        for name, value in PALETTE.items():
            with self.subTest(token=name):
                self.assertEqual(tokens()[name].lower(), value)

    def test_theme_colour_and_manifest_background(self) -> None:
        self.assertEqual(resolve("--ts-primary"), brand.THEME_COLOR)
        self.assertEqual(resolve("--ts-surface"), brand.MANIFEST_BACKGROUND)

    def test_primary_rgb_is_the_primary_colour(self) -> None:
        hex_colour = resolve("--ts-primary").lstrip("#")
        rgb = ", ".join(str(int(hex_colour[i : i + 2], 16)) for i in (0, 2, 4))
        self.assertEqual(tokens()["--ts-primary-rgb"], rgb)

    def test_program_tokens_default_to_the_primary(self) -> None:
        self.assertEqual(tokens()["--ts-program"], "var(--ts-primary)")
        self.assertEqual(tokens()["--ts-program-rgb"], "var(--ts-primary-rgb)")
        self.assertEqual(tokens()["--ts-program-tanach"], PALETTE["--ts-teal"])

    def test_the_font_stylesheet_loads_every_brand_family(self) -> None:
        loaded = {
            name.replace("+", " ")
            for name in re.findall(r"family=([^:&]+)", brand.FONTS_URL)
        }
        for name, value in tokens().items():
            if name.startswith("--ts-font-"):
                with self.subTest(token=name):
                    self.assertIn(font_families(value)[0], loaded)

    def test_other_stylesheets_use_the_tokens_not_their_own_brand_values(self) -> None:
        families = {
            family
            for name, value in tokens().items()
            if name.startswith("--ts-font-")
            for family in font_families(value)
            if family not in {"sans-serif", "serif"}
        }
        for sheet in sorted(CSS.glob("*.css")):
            if sheet.name in NOT_THEMED:
                continue
            css = sheet.read_text()
            with self.subTest(sheet=sheet.name):
                for family in families:
                    self.assertNotIn(family, css)
                for colour in PALETTE.values():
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
                    f'rel="apple-touch-icon" sizes="180x180" href="{brand.APPLE_TOUCH_ICON.url}"',
                    html,
                )
                self.assertIn(brand.FONTS_URL.replace("&", "&amp;"), html)
                # The tokens load before any stylesheet that uses them
                sheets = re.findall(r'href="[^"]*/web/css/([\w.-]+\.css)"', html)
                self.assertEqual(sheets[0], "brand.css")

    def test_headers_and_footers_show_the_brand_logos(self) -> None:
        for path in (STUDY_PAGE, MARKETING_PAGE):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                logos = re.findall(
                    r'<img class="ts-logo ([\w-]+)" src="([^"]+)" alt="([^"]+)"', html
                )
                self.assertEqual(
                    logos,
                    [
                        (
                            "top-menu-logo-img",
                            brand.HEADER_LOGO.url,
                            brand.HEADER_LOGO.alt,
                        ),
                        ("footer-logo", brand.FOOTER_LOGO.url, brand.FOOTER_LOGO.alt),
                    ],
                )

    def test_the_home_page_shows_the_primary_logo(self) -> None:
        self.assertContains(
            self.client.get("/"),
            f'<img src="{brand.PRIMARY_LOGO.url}" alt="{brand.PRIMARY_LOGO.alt}"',
        )

    def test_manifest_uses_the_brand(self) -> None:
        manifest = json.loads(self.client.get("/manifest.webmanifest").content)
        self.assertEqual(manifest["theme_color"], brand.THEME_COLOR)
        self.assertEqual(manifest["background_color"], brand.MANIFEST_BACKGROUND)
        self.assertEqual(
            [(i["src"], i["sizes"], i["purpose"]) for i in manifest["icons"]],
            [(i.url, i.sizes, i.purpose) for i in brand.MANIFEST_ICONS],
        )

    def test_brand_files_are_on_the_cdn_in_the_brand_directory(self) -> None:
        files: tuple[brand.Logo | brand.Icon, ...] = (
            brand.HEADER_LOGO,
            brand.FOOTER_LOGO,
            brand.PRIMARY_LOGO,
            *brand.FAVICONS,
            brand.APPLE_TOUCH_ICON,
            *brand.MANIFEST_ICONS,
        )
        for file in files:
            with self.subTest(file=file.path):
                self.assertTrue(
                    file.url.startswith(f"{settings.CDN_BASE_URL}/assets/brand/")
                )


class TaglineTests(TestCase):
    """The tagline: English first, the Hebrew beside it in Hebrew script."""

    TAGLINE = (
        '<span class="tagline-en">Word by word. Pasuk by pasuk.</span> '
        '<span class="tagline-he" lang="he" dir="rtl">מאל״ף ועד תי״ו</span>'
    )

    def test_the_tagline_is_written_exactly(self) -> None:
        self.assertEqual(brand.TAGLINE.english, "Word by word. Pasuk by pasuk.")
        # Gershayim (U+05F4), not a quotation mark
        self.assertEqual(brand.TAGLINE.hebrew, "מאל\u05f4ף ועד תי\u05f4ו")

    def test_the_home_page_hero_shows_the_tagline_under_the_logo(self) -> None:
        html = self.client.get("/").content.decode()
        hero = re.search(
            rf'<img src="{re.escape(brand.PRIMARY_LOGO.url)}"[^>]*>\s*'
            r'<p class="tagline tagline-hero">(.*?)</p>',
            html,
        )
        self.assertIsNotNone(hero)
        assert hero is not None
        self.assertEqual(hero.group(1), self.TAGLINE)

    def test_the_footer_shows_the_tagline_beside_the_logo(self) -> None:
        for path in ("/", STUDY_PAGE, MARKETING_PAGE):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                footer = html[html.rindex("<footer") :]
                self.assertRegex(
                    footer,
                    r'class="ts-logo footer-logo"[^>]*></a>\s*'
                    r'<p class="tagline tagline-footer">'
                    + re.escape(self.TAGLINE)
                    + "</p>",
                )

    def test_only_the_home_page_hero_has_the_tagline(self) -> None:
        self.assertNotContains(self.client.get(MARKETING_PAGE), "tagline-hero")

    def test_the_home_page_description_opens_with_the_tagline(self) -> None:
        response = self.client.get("/")
        for tag in ('name="description"', 'property="og:description"'):
            with self.subTest(tag=tag):
                self.assertRegex(
                    response.content.decode(),
                    rf'<meta {tag} content="Word by word\. Pasuk by pasuk\. ',
                )
