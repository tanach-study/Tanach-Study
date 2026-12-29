"""The program colours: the mapping, its contrast, and the pages that read it."""

import math
import re
from pathlib import Path

from django.test import SimpleTestCase, TestCase, override_settings
from pydantic import ValidationError

from tssite.catalog.api import library
from tssite.testing import make_recording
from web.programs import (
    AA,
    BRAND,
    CARD_CREAM,
    CREAM,
    PROGRAMS,
    SLUGS,
    WHITE,
    brand,
    contrast,
    get_program,
)
from web.schemas import ProgramBlock, marketing_pages


def _oklch(hex_color: str) -> tuple[float, float]:
    """A colour's OKLCH lightness and hue in degrees."""
    value = hex_color.lstrip("#")
    srgb = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb
    ]
    lms = [
        (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3),
        (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3),
        (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3),
    ]
    light = 0.2104542553 * lms[0] + 0.7936177850 * lms[1] - 0.0040720468 * lms[2]
    a = 1.9779984951 * lms[0] - 2.4285922050 * lms[1] + 0.4505937099 * lms[2]
    b2 = 0.0259040371 * lms[0] + 0.7827717662 * lms[1] - 0.8086757660 * lms[2]
    return light, math.degrees(math.atan2(b2, a))


CSS = Path(__file__).parent / "static" / "web" / "css" / "programs.css"

# The brand guide's table "Programs" (docs/design/brand-guide.md): cream on accent.
GUIDE_CREAM_ON_ACCENT = {
    "tanach": 4.7,
    "sefer": 4.6,
    "parasha": 5.5,
    "parasha-plus": 5.5,
    "mishna": 5.9,
    "talmud": 3.3,
    "tehillim": 7.0,
    "emunah": 3.7,
}


class ContrastTests(SimpleTestCase):
    def test_contrast_matches_known_values(self) -> None:
        self.assertAlmostEqual(contrast("#000000", "#FFFFFF"), 21.0)
        self.assertAlmostEqual(contrast("#777777", "#777777"), 1.0)
        # the guide: ink on cream 13.8:1, cream on night 16.3:1
        self.assertAlmostEqual(contrast("#2B2118", CREAM), 13.8, places=1)
        self.assertAlmostEqual(contrast(CREAM, "#15120F"), 16.3, places=1)
        self.assertEqual(contrast("#00748D", CREAM), contrast(CREAM, "#00748D"))


class BrandTests(SimpleTestCase):
    def test_the_eight_programs_in_the_guides_order(self) -> None:
        self.assertEqual(
            [p.name for p in BRAND],
            [
                "Tanach Study",
                "Sefer Study",
                "Parasha Study",
                "Parasha Plus",
                "Mishna Study",
                "Talmud Study",
                "Tehillim Study",
                "Emunah Study",
            ],
        )
        self.assertEqual(len(SLUGS), 8)

    def test_accents_reproduce_the_guides_contrast_table(self) -> None:
        for program in BRAND:
            with self.subTest(program.slug):
                ratio = contrast(CREAM, program.accent)
                self.assertEqual(round(ratio, 1), GUIDE_CREAM_ON_ACCENT[program.slug])

    def test_safe_colour_passes_aa_on_every_light_ground(self) -> None:
        for program in BRAND:
            for ground in (CREAM, CARD_CREAM, WHITE):
                with self.subTest(program.slug, ground=ground):
                    self.assertGreaterEqual(contrast(program.safe, ground), AA)

    def test_a_text_shade_only_where_the_accent_fails(self) -> None:
        for program in BRAND:
            accent_passes = all(
                contrast(program.accent, g) >= AA for g in (CREAM, CARD_CREAM, WHITE)
            )
            with self.subTest(program.slug):
                self.assertEqual(bool(program.text), not accent_passes)
        shaded = {p.slug for p in BRAND if p.safe != p.accent}
        self.assertEqual(shaded, {"talmud", "emunah"})

    def test_text_shades_are_the_accent_darker(self) -> None:
        for program in BRAND:
            if not program.text:
                continue
            with self.subTest(program.slug):
                light, hue = _oklch(program.accent)
                text_light, text_hue = _oklch(program.text)
                self.assertLess(text_light, light)
                self.assertLess(abs(text_hue - hue), 1.0)
                # dark enough for AA, and no darker than it needs to be
                self.assertLess(contrast(CREAM, program.text), 5.0)

    def test_accents_are_visible_as_graphics_and_large_text(self) -> None:
        # WCAG 1.4.11 and large text: 3:1 against the page
        for program in BRAND:
            for ground in (CREAM, WHITE):
                with self.subTest(program.slug, ground=ground):
                    self.assertGreaterEqual(contrast(program.accent, ground), 3.0)

    def test_name_splits_for_the_accent_word(self) -> None:
        self.assertEqual(
            (brand("mishna").lead, brand("mishna").accent_word), ("Mishna", "Study")
        )
        plus = brand("parasha-plus")
        self.assertEqual((plus.lead, plus.accent_word), ("Parasha", "Plus"))

    def test_unknown_slug(self) -> None:
        with self.assertRaises(KeyError):
            brand("haftara")


def _declarations(path: Path) -> dict[str, str]:
    """The custom properties a stylesheet declares, by name."""
    text = path.read_text(encoding="utf-8")
    return dict(re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", text))


def _resolve(value: str, tokens: dict[str, str]) -> str:
    """A value with var(--name) replaced by its declaration, upper-cased if a colour."""
    while (match := re.fullmatch(r"var\((--[a-z0-9-]+)\)", value.strip())) is not None:
        value = tokens[match.group(1)]
    return value.strip().upper() if value.strip().startswith("#") else value.strip()


class StylesheetTests(SimpleTestCase):
    """programs.css, read with brand.css's tokens, holds the same values as BRAND."""

    def setUp(self) -> None:
        self.css = CSS.read_text(encoding="utf-8")
        self.tokens = _declarations(CSS.parent / "brand.css") | _declarations(CSS)

    def test_variables_match_brand(self) -> None:
        for p in BRAND:
            with self.subTest(p.slug):
                for name, value in (
                    (f"--program-{p.slug}", p.accent),
                    (f"--program-{p.slug}-safe", p.safe),
                    (f"--program-{p.slug}-on-dark", p.on_dark),
                ):
                    self.assertEqual(_resolve(self.tokens[name], self.tokens), value)

    def test_brand_css_has_the_same_accents(self) -> None:
        for p in BRAND:
            with self.subTest(p.slug):
                token = self.tokens[f"--ts-program-{p.slug}"]
                self.assertEqual(_resolve(token, self.tokens), p.accent)

    def test_a_class_for_every_program(self) -> None:
        for p in BRAND:
            with self.subTest(p.slug):
                rule = re.search(
                    r"\.program-" + re.escape(p.slug) + r" \{([^}]*)\}", self.css
                )
                assert rule is not None
                self.assertIn(f"--program: var(--program-{p.slug});", rule.group(1))
                self.assertIn(
                    f"--program-safe: var(--program-{p.slug}-safe);", rule.group(1)
                )
                self.assertIn(f"--program-rgb: {p.rgb};", rule.group(1))


ACTION = "#12343F"
"""brand.css's --ts-action: the colour of every button that belongs to no program."""

# The generic buttons: each rule's selector, and the stylesheet it is in.
GENERIC_BUTTONS = (
    ("site.css", ".btn, .btn-large, .btn-small"),
    ("marketing.css", ".button"),
    ("dock.css", ".ts-play"),
    ("schedules.css", ".sched .btn"),
    ("learned.css", ".learned.is-learned .learned-button"),
    ("top-menu.css", ".top-menu-sign-in"),
)


def _rule(sheet: str, selector: str) -> str:
    text = (CSS.parent / sheet).read_text(encoding="utf-8")
    match = re.search(r"(?:^|\n)" + re.escape(selector) + r" \{([^}]*)\}", text)
    assert match is not None, (sheet, selector)
    return match.group(1)


class ActionColourTests(SimpleTestCase):
    """Buttons that belong to no program share one colour; a program's controls take
    the program's colour."""

    def setUp(self) -> None:
        self.tokens = _declarations(CSS.parent / "brand.css") | _declarations(CSS)

    def test_action_is_the_navy(self) -> None:
        self.assertEqual(_resolve(self.tokens["--ts-action"], self.tokens), ACTION)
        on_action = _resolve(self.tokens["--ts-on-action"], self.tokens)
        self.assertEqual(on_action, CREAM)
        self.assertGreaterEqual(contrast(on_action, ACTION), AA)
        self.assertGreaterEqual(contrast(ACTION, CREAM), AA)

    def test_generic_buttons_use_the_action_colour(self) -> None:
        for sheet, selector in GENERIC_BUTTONS:
            with self.subTest(sheet, selector=selector):
                rule = _rule(sheet, selector)
                self.assertRegex(rule, r"background(-color)?: var\(--ts-action\)")
                self.assertNotIn("--program", rule)
        download = _rule("dock.css", ".ts-download")
        self.assertIn("color: var(--ts-action)", download)

    def test_program_controls_use_their_program(self) -> None:
        for cls, slug in (
            ("tsblue", "tanach"),
            ("msred", "mishna"),
            ("psgreen", "parasha"),
            ("psplusgreen", "parasha-plus"),
            ("talmudgold", "talmud"),
        ):
            with self.subTest(cls):
                rule = _rule("site.css", "." + cls)
                self.assertIn(f"var(--program-{slug}-safe)", rule)
        chip = _rule("library.css", ".program-chips .chip.is-on")
        self.assertIn("background: var(--program-safe)", chip)

    def test_text_controls_use_the_action_colour(self) -> None:
        # the layout switch on the Tanach perek page, and the ticks of the
        # ניקוד / טעמים switches
        for selector in (
            '.text-layout input[type="radio"] + span',
            '.text-layout input[type="radio"]:checked + span',
        ):
            with self.subTest(selector):
                self.assertIn("var(--ts-action)", _rule("perek-text.css", selector))
        tick = _rule("site.css", '[type="checkbox"]:checked + span:not(.lever)::before')
        self.assertIn("var(--ts-action)", tick)
        box = _rule(
            "text.css",
            '.text-toolbar-switch input[type="checkbox"]:not(:checked) + span::before',
        )
        self.assertIn("var(--ts-action)", box)

    def test_language_buttons_are_generic(self) -> None:
        partial = (
            Path(__file__).parent
            / "templates"
            / "web"
            / "partials"
            / "language_selector.html"
        ).read_text(encoding="utf-8")
        self.assertEqual(partial.count('class="waves-effect waves-light btn col'), 3)
        self.assertNotIn("button_class", partial)

    def test_no_stylesheet_colours_a_generic_button_by_program(self) -> None:
        for path in CSS.parent.glob("*.css"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertNotRegex(text, r"\.button[^{]*\{[^}]*--program")
                self.assertNotRegex(text, r"\.ts-(play|download)[^{]*\{[^}]*--program")


class ThemeTests(SimpleTestCase):
    def test_every_theme_names_a_brand_program(self) -> None:
        for key, theme in PROGRAMS.items():
            with self.subTest(key):
                self.assertIn(theme["slug"], SLUGS)

    def test_get_program_carries_the_brand_colours(self) -> None:
        talmud = get_program("talmudstudy")
        self.assertEqual(talmud["accent"], "#B8741A")
        self.assertEqual(talmud["safe"], "#995E07")
        self.assertEqual(talmud["main_rgb"], "184, 116, 26")
        self.assertEqual(get_program()["slug"], "tanach")

    def test_library_programs_are_brand_programs(self) -> None:
        for key, _, _ in library.PROGRAMS:
            with self.subTest(key):
                self.assertIn(key, SLUGS)


class MarketingTests(TestCase):
    def test_home_has_a_row_for_each_program(self) -> None:
        home = marketing_pages()["home"]
        rows = [
            b.program for b in home.blocks if isinstance(b, ProgramBlock) and b.program
        ]
        self.assertEqual(sorted(rows), sorted(SLUGS))

    def test_program_blocks_show_their_programs_lockup(self) -> None:
        block = ProgramBlock.model_validate({"type": "program", "program": "mishna"})
        self.assertEqual(
            block.image,
            "assets/brand/v1/divisions/mishna/mishna_horizontal-endorsed_color-on-light.svg",
        )
        self.assertEqual(block.alt, "Mishna Study, משנה, a Tanach Study program")
        plus = ProgramBlock.model_validate(
            {"type": "program", "program": "parasha-plus"}
        )
        self.assertIn(
            "divisions/parashaplus/parashaplus_horizontal-endorsed_", plus.image
        )
        tanach = ProgramBlock.model_validate({"type": "program", "program": "tanach"})
        self.assertIn(
            "divisions/tanach/tanach_horizontal_color-on-light.svg", tanach.image
        )
        own = ProgramBlock.model_validate(
            {"type": "program", "program": "tanach", "image": "x.png", "alt": "X"}
        )
        self.assertEqual((own.image, own.alt), ("x.png", "X"))

    def test_every_program_block_has_an_image_and_alt(self) -> None:
        for key, page in marketing_pages().items():
            for block in page.blocks:
                if isinstance(block, ProgramBlock) and block.program:
                    with self.subTest(key, program=block.program):
                        self.assertTrue(
                            block.image.startswith("assets/brand/v1/divisions/")
                        )
                        self.assertTrue(block.alt)

    def test_unknown_program_fails_at_load(self) -> None:
        with self.assertRaises(ValidationError):
            ProgramBlock.model_validate({"type": "program", "program": "haftara"})

    def test_home_rows_carry_the_program_class(self) -> None:
        response = self.client.get("/")
        for slug in SLUGS:
            self.assertContains(response, f"program row program-{slug}")
        # every program lockup is drawn in the same box (marketing.css .lockup)
        self.assertContains(response, 'class="lockup"', count=len(SLUGS))
        self.assertContains(response, "web/css/programs.css")


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
class PagesTests(TestCase):
    def test_study_pages_set_their_program_on_the_body(self) -> None:
        make_recording(section="yehoshua", unit="1", audio="a.mp3")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, '<body class="program-tanach">')

    def test_talmud_pages_take_talmuds_colours(self) -> None:
        response = self.client.get("/talmud-study/parts/")
        self.assertContains(response, '<body class="program-talmud">')
        self.assertContains(response, "card talmudgold btn")

    def test_mishna_perek_language_buttons_are_generic(self) -> None:
        make_recording(
            division="mishna",
            segment="zeraim",
            section="berachot",
            unit="1",
            part="1",
            audio="a.mp3",
        )
        response = self.client.get("/mishna-study/perek/zeraim/berachot/1/")
        self.assertContains(response, 'data-action="select-language"', count=3)
        self.assertNotContains(response, "btn msred")
        self.assertContains(response, "active msred")

    def test_mishna_parts_take_mishnas_colours(self) -> None:
        response = self.client.get("/mishna-study/parts/")
        self.assertContains(response, '<body class="program-mishna">')
        self.assertContains(response, "card msred btn")

    def test_library_chips_and_rows_carry_their_program(self) -> None:
        make_recording(section="yehoshua", unit="1", audio="a.mp3")
        make_recording(
            division="mishna", segment="zeraim", section="berachot", unit="1", part="2"
        )
        response = self.client.get("/library/?program=mishna")
        self.assertContains(response, 'class="chip program-dot program-mishna is-on"')
        library_css = (CSS.parent / "library.css").read_text(encoding="utf-8")
        self.assertIn(".chip.is-on { background: var(--program-safe);", library_css)
        self.assertContains(response, 'class="chip program-dot program-talmud"')
        self.assertContains(
            response, '<span class="program-dot program-mishna">Mishna Study</span>'
        )
