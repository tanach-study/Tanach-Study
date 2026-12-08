"""Spec 38: the Hebrew interface (under /he/, behind a setting) and an
accessibility pass (skip link, labels, alt text, contrast)."""

import re
from html.parser import HTMLParser
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import translation

from tssite.progress.api import interface_language
from tssite.testing import (
    CDN_STORAGE,
    GOOGLE_ON,
    make_image,
    make_learner,
    make_recording,
    make_use,
)
from web import i18n
from web.management.commands.compile_po import compile_po, parse_po

HEBREW_ON = {"HEBREW_INTERFACE_ENABLED": True}
PEREK = "/tanach-study/perakim/yehoshua/1/"


@override_settings(**HEBREW_ON)
class HebrewPagesTests(TestCase):
    def test_the_hebrew_home_page_is_right_to_left_with_hebrew_menus(self) -> None:
        response = self.client.get("/he/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('<html lang="he" dir="rtl">', html)
        self.assertIn("rtl.css", html)
        self.assertEqual(response["Content-Language"], "he")
        for hebrew in ("בית", "אודות", "הרשמה", "אירועים", "תרומה", "צור קשר"):
            self.assertIn(f">{hebrew}</a>", html)
        # the menu links stay inside the Hebrew site
        self.assertIn('href="/he/about/"', html)
        self.assertNotIn(">Donate</a>", html)

    def test_a_page_without_hebrew_copy_says_so_and_keeps_the_english_body(
        self,
    ) -> None:
        html = self.client.get("/he/about/").content.decode()
        self.assertIn("הדף הזה עוד לא תורגם לעברית", html)
        self.assertIn('<div lang="en" dir="ltr">', html)

    def test_the_english_page_is_unchanged(self) -> None:
        html = self.client.get("/about/").content.decode()
        self.assertIn('<html lang="en">', html)
        self.assertNotIn("rtl.css", html)
        self.assertNotIn("הדף הזה עוד לא תורגם", html)
        self.assertIn(">Donate</a>", html)
        self.assertEqual(self.client.get("/about/")["Content-Language"], "en")

    def test_the_perek_page_in_hebrew(self) -> None:
        make_recording(unit="6", section="shofetim", section_title="Shofetim")
        make_recording(unit="5", section="shofetim", section_title="Shofetim")
        make_recording(unit="7", section="shofetim", section_title="Shofetim")
        response = self.client.get("/he/tanach-study/perakim/shofetim/6/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('<html lang="he" dir="rtl">', html)
        for hebrew in (
            "הפרק הבא",
            "הפרק הקודם",
            "סימון כנלמד",
            "האזנה",
            "אופן הצגת הטקסט",
        ):
            self.assertIn(hebrew, html)
        self.assertIn('href="/he/tanach-study/perakim/shofetim/7/"', html)
        self.assertIn('href="/he/tanach-study/sefarim/shofetim/"', html)
        # the English page is not touched
        english = self.client.get("/tanach-study/perakim/shofetim/6/").content.decode()
        self.assertIn('<html lang="en">', english)
        self.assertIn("Next Perek", english)
        self.assertIn('href="/tanach-study/perakim/shofetim/7/"', english)

    def test_the_perek_heading_uses_the_hebrew_name_and_numeral(self) -> None:
        make_recording(unit="6", section="shofetim", section_title="Shofetim")
        html = self.client.get("/he/tanach-study/perakim/shofetim/6/").content.decode()
        self.assertIn("ספר שופטים פרק ו׳", html)
        self.assertIn("<h3>ספר שופטים פרק ו׳</h3>", html)
        # the English-only subtitle is hidden when the heading is already Hebrew
        self.assertNotIn("Sefer Shofetim Perek 6", html)
        english = self.client.get("/tanach-study/perakim/shofetim/6/").content.decode()
        self.assertIn("Sefer Shofetim Perek 6", english)
        self.assertIn("שופטים ו׳", english)

    def test_the_two_languages_link_to_each_other(self) -> None:
        english = self.client.get("/library/").content.decode()
        self.assertIn('class="language-switch" href="/he/library/"', english)
        self.assertIn(
            '<link rel="alternate" hreflang="he" href="http://testserver/he/library/">',
            english,
        )
        self.assertIn(
            '<link rel="alternate" hreflang="x-default" href="http://testserver/library/">',
            english,
        )
        hebrew = self.client.get("/he/library/").content.decode()
        self.assertIn('class="language-switch" href="/library/"', hebrew)
        self.assertIn(">English</a>", hebrew)
        self.assertIn('hreflang="en" href="http://testserver/library/"', hebrew)

    def test_pages_with_no_hebrew_address_have_no_switch(self) -> None:
        html = self.client.get("/print/week/").content
        self.assertNotIn(b"language-switch", html)
        self.assertEqual(self.client.get("/he/print/week/").status_code, 404)
        self.assertEqual(self.client.get("/he/no-such-page/").status_code, 404)

    def test_the_language_comes_from_the_address_alone(self) -> None:
        for path in ("/", "/he/", PEREK, "/he" + PEREK, "/library/", "/he/library/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                vary = response.get("Vary", "").lower()
                self.assertNotIn("cookie", vary)
                self.assertNotIn("accept-language", vary)
        # a cookie or a header never changes the language a page is in
        self.client.cookies["django_language"] = "he"
        english = self.client.get("/about/", headers={"accept-language": "he"})
        self.assertIn(b'<html lang="en">', english.content)
        hebrew = self.client.get("/he/about/", headers={"accept-language": "en"})
        self.assertIn(b'<html lang="he" dir="rtl">', hebrew.content)

    def test_the_pages_are_cacheable_in_both_languages(self) -> None:
        for path in ("/he/", "/he/library/", "/he/about/"):
            self.assertIn("public", self.client.get(path)["Cache-Control"])

    def test_files_and_data_have_one_address(self) -> None:
        self.assertEqual(self.client.get("/he/robots.txt").status_code, 404)
        self.assertEqual(self.client.get("/robots.txt").status_code, 200)
        self.assertEqual(self.client.get("/manifest.webmanifest").status_code, 200)

    def test_the_library_chrome_is_in_hebrew(self) -> None:
        html = self.client.get("/he/library/").content.decode()
        self.assertIn(">ספרייה<", html)
        self.assertIn("כל הקלטה, כל מסלול, כל מורה.", html)
        self.assertIn("סינון", html)
        self.assertIn('action="/he/library/"', html)

    @override_settings(
        SEE_IT_ENABLED=True,
        LOCAL_CDN_ROOT="",
        CDN_BASE_URL="https://cdn.example.com",
        **CDN_STORAGE,
    )
    def test_the_see_it_panel_is_in_hebrew(self) -> None:
        book = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        ).part.unit.book
        make_use(make_image("shown", title_en="Winepress"), book, 6, 11)
        html = self.client.get("/he/tanach-study/perakim/shofetim/6/").content.decode()
        self.assertIn(">ראו זאת<", html)
        self.assertIn("תמונות שיעזרו לכם לדמיין את הפרק.", html)
        self.assertIn("כל קרדיטי התמונות", html)
        self.assertIn("התמונה הבאה", html)
        self.assertIn('data-t-of="{current} מתוך {total}"', html)
        self.assertIn('href="/he/credits/images/"', html)
        # the book name next to the verse is Hebrew
        self.assertIn("שופטים 6:11", html)
        self.assertNotIn(">See it<", html)

    def test_javascript_strings_are_in_the_hebrew_catalog(self) -> None:
        make_recording(unit="6", section="shofetim", section_title="Shofetim")
        html = self.client.get("/he/tanach-study/perakim/shofetim/6/").content.decode()
        self.assertIn('id="ts-i18n"', html)
        self.assertIn("חיפוש בתנ״ך", html)
        self.assertIn("/he/search/phrase/", html)
        self.assertIn("המשך מ־{time}", html)
        self.assertIn("שינה בעוד {time}", html)
        self.assertIn("/static/web/js/i18n.js", html)


class HebrewOffTests(TestCase):
    """D-32: until it is decided the Hebrew interface does not exist."""

    def test_he_is_a_404_and_nothing_links_to_it(self) -> None:
        self.assertFalse(settings.HEBREW_INTERFACE_ENABLED)
        self.assertEqual(self.client.get("/he/").status_code, 404)
        self.assertEqual(self.client.get("/he/library/").status_code, 404)
        html = self.client.get("/library/").content.decode()
        self.assertNotIn("/he/", html)
        self.assertNotIn("hreflang", html)
        self.assertNotIn("language-switch", html)
        self.assertNotIn("rtl.css", html)


class AddressTests(SimpleTestCase):
    def test_english_path(self) -> None:
        self.assertEqual(i18n.english_path("/he/library/"), "/library/")
        self.assertEqual(i18n.english_path("/he"), "/")
        self.assertEqual(i18n.english_path("/library/"), "/library/")
        self.assertEqual(i18n.english_path("/hebrew/"), "/hebrew/")

    @override_settings(**HEBREW_ON)
    def test_localized_only_in_hebrew_and_only_where_a_page_exists(self) -> None:
        self.assertEqual(i18n.localized("/library/"), "/library/")
        with translation.override("he"):
            self.assertEqual(
                i18n.localized("/library/?q=x#top"), "/he/library/?q=x#top"
            )
            self.assertEqual(i18n.localized("/"), "/he/")
            self.assertEqual(i18n.localized("/print/week/"), "/print/week/")
            self.assertEqual(
                i18n.localized("https://example.org/"), "https://example.org/"
            )

    @override_settings(HEBREW_INTERFACE_ENABLED=False)
    def test_nothing_is_localized_while_off(self) -> None:
        with translation.override("he"):
            self.assertEqual(i18n.localized("/library/"), "/library/")


@override_settings(**GOOGLE_ON, **HEBREW_ON)
class HeadingTests(SimpleTestCase):
    def test_the_hebrew_perek_heading_uses_the_library_name_and_gematriya(self) -> None:
        with translation.override("he"):
            self.assertEqual(
                i18n.perek_heading("shofetim", "Shofetim", 6),
                "ספר שופטים פרק ו׳",
            )
            self.assertEqual(i18n.sefer_heading("shofetim", "Shofetim"), "ספר שופטים")
        with translation.override("en"):
            self.assertEqual(
                i18n.perek_heading("shofetim", "Shofetim", 6),
                "Sefer Shofetim Perek 6",
            )
            self.assertEqual(
                i18n.sefer_heading("shofetim", "Shofetim"), "Sefer Shofetim"
            )


@override_settings(**GOOGLE_ON, **HEBREW_ON)
class AccountLanguageTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.client.force_login(self.learner)

    def test_the_language_is_saved_on_the_account(self) -> None:
        self.assertEqual(interface_language(self.learner), "en")
        response = self.client.post(
            "/accounts/preferences/",
            {"ui_language": "he"},
            content_type="application/json",
        )
        self.assertEqual(response.json()["ui_language"], "he")
        self.assertEqual(interface_language(self.learner), "he")
        self.assertEqual(
            self.client.get("/accounts/preferences/").json()["ui_language"], "he"
        )

    def test_a_language_that_is_not_offered_is_refused(self) -> None:
        for body in ({"ui_language": "fr"}, {}, {"ui_language": "he", "x": 1}):
            with self.subTest(body=body):
                response = self.client.post(
                    "/accounts/preferences/", body, content_type="application/json"
                )
                self.assertEqual(response.status_code, 400)
        self.assertEqual(interface_language(self.learner), "en")

    def test_a_learners_own_pages_follow_their_language(self) -> None:
        english = self.client.get("/accounts/today/")
        self.assertIn(b'<html lang="en">', english.content)
        self.client.post(
            "/accounts/preferences/",
            {"ui_language": "he"},
            content_type="application/json",
        )
        hebrew = self.client.get("/accounts/today/")
        self.assertIn(b'<html lang="he" dir="rtl">', hebrew.content)
        self.assertEqual(hebrew["Content-Language"], "he")
        self.assertIn("no-store", hebrew["Cache-Control"])
        # and a public page is not affected by who is looking
        self.assertIn(b'<html lang="en">', self.client.get("/about/").content)

    @override_settings(HEBREW_INTERFACE_ENABLED=False)
    def test_while_off_the_saved_language_changes_nothing(self) -> None:
        self.client.post(
            "/accounts/preferences/",
            {"ui_language": "he"},
            content_type="application/json",
        )
        self.assertIn(b'<html lang="en">', self.client.get("/accounts/today/").content)


class CatalogTests(SimpleTestCase):
    """Every string a template or view marks for translation has a Hebrew one,
    and the committed .mo is the compiled .po (the image has no gettext)."""

    po = Path(settings.LOCALE_PATHS[0]) / "he" / "LC_MESSAGES" / "django.po"

    def marked_strings(self) -> set[str]:
        found: set[str] = set()
        web = Path(__file__).parent
        for template in (web / "templates").rglob("*.html"):
            text = template.read_text(encoding="utf-8")
            for match in re.finditer(
                r"""\{% (?:translate|trans) (?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""",
                text,
            ):
                found.add((match.group(1) or match.group(2)).replace('\\"', '"'))
            for match in re.finditer(
                r"\{% blocktranslate[^%]*%\}(.*?)\{% endblocktranslate %\}", text, re.S
            ):
                body = match.group(1).strip()
                body = re.sub(r"\{\{ (\w+) \}\}", r"%(\1)s", body)
                found.add(body)
        for py in [*(web / "views").glob("*.py"), web / "i18n.py"]:
            for match in re.finditer(
                r'gettext(?:_noop)?\("((?:[^"\\]|\\.)*)"\)',
                py.read_text(encoding="utf-8"),
            ):
                found.add(match.group(1))
        return found

    def test_every_marked_string_is_translated(self) -> None:
        translated = parse_po(self.po.read_text(encoding="utf-8"))
        missing = sorted(self.marked_strings() - set(translated))
        self.assertEqual(missing, [])

    def test_no_translation_is_left_out_or_stale(self) -> None:
        translated = parse_po(self.po.read_text(encoding="utf-8"))
        unused = sorted(set(translated) - self.marked_strings() - {""})
        self.assertEqual(unused, [])

    def test_the_compiled_catalog_matches_the_po(self) -> None:
        self.assertEqual(self.po.with_suffix(".mo").read_bytes(), compile_po(self.po))

    def test_the_catalog_loads(self) -> None:
        with translation.override("he"):
            self.assertEqual(translation.gettext("Home"), "בית")
        with translation.override("en"):
            self.assertEqual(translation.gettext("Home"), "Home")

    def test_compile_command_writes_the_same_bytes(self) -> None:
        before = self.po.with_suffix(".mo").read_bytes()
        call_command("compile_po", stdout=open("/dev/null", "w"))  # noqa: SIM115
        self.assertEqual(self.po.with_suffix(".mo").read_bytes(), before)


class A11yParser(HTMLParser):
    """Collects what an automated accessibility check needs from one page."""

    FORM = {"input", "select", "textarea"}
    UNLABELLED_OK = {"hidden", "submit", "button", "image"}

    def __init__(self) -> None:
        super().__init__()
        self.html_attrs: dict[str, str | None] = {}
        self.mains = 0
        self.ids: list[str] = []
        self.images_without_alt: list[str] = []
        self.label_for: set[str] = set()
        self.fields: list[dict[str, str | None] | None] = []
        self.field_labelled: list[bool] = []
        self.open_label = 0
        self.first_link: str | None = None
        self.in_body = False
        self.stack: list[tuple[str, dict[str, str | None], str]] = []
        self.empty_controls: list[str] = []
        self.field_attrs: list[dict[str, str | None]] = []
        self.label_wrapped: list[bool] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "html":
            self.html_attrs = a
        if tag == "body":
            self.in_body = True
        if a.get("id"):
            self.ids.append(a["id"] or "")
        if tag == "main":
            self.mains += 1
        if tag == "img" and "alt" not in a:
            self.images_without_alt.append(a.get("src") or "")
        if tag == "label":
            self.open_label += 1
            if a.get("for"):
                self.label_for.add(a["for"] or "")
        if tag in self.FORM and (a.get("type") or "text") not in self.UNLABELLED_OK:
            self.field_attrs.append(a)
            self.label_wrapped.append(self.open_label > 0)
        if tag == "a" and self.in_body and self.first_link is None:
            self.first_link = a.get("href")
        if tag in ("a", "button"):
            self.stack.append((tag, a, ""))
        if tag == "img" and self.stack:
            kind, attrs0, text = self.stack[-1]
            self.stack[-1] = (kind, attrs0, text + (a.get("alt") or ""))

    def handle_endtag(self, tag: str) -> None:
        if tag == "label":
            self.open_label -= 1
        if tag in ("a", "button") and self.stack:
            kind, attrs, text = self.stack.pop()
            if kind == "a" and "href" not in attrs:
                return
            named = (
                text.strip()
                or attrs.get("aria-label")
                or attrs.get("aria-labelledby")
                or attrs.get("title")
            )
            if not named:
                self.empty_controls.append(f"<{kind} {attrs}>")

    def handle_data(self, data: str) -> None:
        if self.stack:
            kind, attrs, text = self.stack[-1]
            self.stack[-1] = (kind, attrs, text + data)

    def problems(self) -> list[str]:
        found: list[str] = []
        if not self.html_attrs.get("lang"):
            found.append("<html> has no lang")
        if self.html_attrs.get("lang") == "he" and self.html_attrs.get("dir") != "rtl":
            found.append("a Hebrew page is not right to left")
        if self.mains != 1:
            found.append(f"{self.mains} <main> landmarks")
        if self.first_link != "#main":
            found.append(f"the first link is {self.first_link!r}, not the skip link")
        if "main" not in self.ids:
            found.append('nothing has id="main"')
        found += [f"image without alt: {src}" for src in self.images_without_alt]
        seen: set[str] = set()
        for identifier in self.ids:
            if identifier in seen:
                found.append(f"duplicate id {identifier!r}")
            seen.add(identifier)
        for attrs, wrapped in zip(self.field_attrs, self.label_wrapped, strict=True):
            named = (
                wrapped
                or attrs.get("aria-label")
                or attrs.get("aria-labelledby")
                or (attrs.get("id") and attrs.get("id") in self.label_for)
            )
            if not named:
                found.append(f"unlabelled field {attrs}")
        found += [f"control with no name: {c}" for c in self.empty_controls]
        return found


@override_settings(**CDN_STORAGE, **HEBREW_ON)
class AccessibilityTests(TestCase):
    PAGES = (
        "/",
        "/about/",
        "/donate/",
        "/contact/",
        "/library/",
        "/schedules/",
        "/search/?q=perek",
        "/teachers/",
        "/parasha-study/this-week/",
        PEREK,
        "/tanach-study/perakim/yehoshua/2/",
        "/tanach-study/teamim/",
        "/tanach-study/teamim/coverage/",
    )

    def setUp(self) -> None:
        # With a recorded file: a recording with none shows a notice, not a player
        make_recording(
            unit="1", section="yehoshua", section_title="Yehoshua", audio="a/1.mp3"
        )

    def test_every_public_page_passes_the_automated_checks(self) -> None:
        for prefix in ("", "/he"):
            for path in self.PAGES:
                with self.subTest(path=prefix + path):
                    response = self.client.get(prefix + path)
                    self.assertEqual(response.status_code, 200)
                    parser = A11yParser()
                    parser.feed(response.content.decode())
                    self.assertEqual(parser.problems(), [])

    def test_the_perek_page_is_keyboard_ready(self) -> None:
        html = self.client.get(PEREK).content.decode()
        # the skip link is first; the menu button is a real button with its state
        self.assertRegex(html, r'<body>\s*<a class="skip-link" href="#main">')
        self.assertIn('<main id="main" tabindex="-1">', html)
        self.assertRegex(
            html,
            r'<button type="button" class="mobile-activator[^>]*aria-expanded="false"',
        )
        # the audio has labelled controls (spec 11)
        self.assertIn('aria-label="Play"', html)
        self.assertIn('aria-label="Playback speed"', html)

    def test_the_top_bar_keeps_each_link_on_one_line_and_fits_narrow_desktops(
        self,
    ) -> None:
        # found in the visual QA pass: "Contact" wrapped onto two lines and the
        # page scrolled sideways between 993 and 1190 px
        site = (Path(__file__).parent / "static/web/css/site.css").read_text()
        self.assertIn(".nav-list a { white-space: nowrap; }", site)
        self.assertIn("(min-width:993px) and (max-width:1366px)", site)
        marketing = (Path(__file__).parent / "static/web/css/marketing.css").read_text()
        self.assertIn(".site-header nav a { white-space: nowrap; }", marketing)

    def test_the_language_buttons_take_the_width_of_their_labels(self) -> None:
        # found in the visual QA pass: "Hebrew/English" was cut off in the Read column
        perek = (Path(__file__).parent / "static/web/css/perek.css").read_text()
        self.assertIn('button.col[data-action="select-language"]', perek)
        self.assertIn("white-space: nowrap", perek)

    def test_the_stylesheet_has_the_basics(self) -> None:
        css = (Path(__file__).parent / "static/web/css/a11y.css").read_text()
        for needle in (":focus-visible", ".skip-link", "prefers-reduced-motion"):
            self.assertIn(needle, css)


def luminance(colour: str) -> float:
    red, green, blue = (int(colour.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4))

    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def contrast(foreground: str, background: str) -> float:
    lighter, darker = sorted(
        (luminance(foreground), luminance(background)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


class ContrastTests(SimpleTestCase):
    """WCAG AA: 4.5:1 for text. The brand colours are read from brand.css."""

    def colours(self) -> dict[str, str]:
        css = (Path(__file__).parent / "static/web/css/brand.css").read_text()
        return dict(re.findall(r"--ts-([\w-]+):\s*(#[0-9a-fA-F]{6})", css))

    def test_text_colours_pass_on_cream_and_white(self) -> None:
        colours = self.colours()
        for name in ("teal", "teal-dark", "ink", "muted", "gold-text"):
            for background in (colours["cream"], "#ffffff"):
                with self.subTest(name=name, background=background):
                    self.assertGreaterEqual(contrast(colours[name], background), 4.5)

    def test_plain_gold_is_not_for_text(self) -> None:
        # 2.8:1 on cream: it is for borders and fills only; --ts-gold-text is for words
        self.assertLess(contrast(self.colours()["gold"], self.colours()["cream"]), 3)
        css_dir = Path(__file__).parent / "static/web/css"
        for sheet in css_dir.glob("*.css"):
            if sheet.name in ("materialize.min.css",):
                continue
            for line in sheet.read_text().splitlines():
                self.assertNotRegex(
                    line, r"(?<![-\w])color:\s*var\(--ts-gold\)", sheet.name
                )


class MediaNoticeHebrewTests(SimpleTestCase):
    """The media-fixes notices ("not yet recorded", "being restored") are chrome,
    so they read in Hebrew on /he/ pages (DRAFT wording, see the strings CSV)."""

    def render(self, state: str, language: str) -> str:
        from django.template.loader import render_to_string

        with translation.override(language):
            return render_to_string("web/partials/media_notice.html", {"state": state})

    def test_missing_and_restoring_are_translated_on_he_pages(self) -> None:
        self.assertIn("עדיין לא הוקלט", self.render("missing", "he"))
        self.assertIn("משוחזרת", self.render("restoring", "he"))

    def test_english_is_unchanged(self) -> None:
        self.assertIn("Not yet recorded.", self.render("missing", "en"))
        self.assertIn(
            "This recording is being restored.", self.render("restoring", "en")
        )
