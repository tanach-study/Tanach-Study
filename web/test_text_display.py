"""Spec 36: the perek text with טעמים and paragraph marks, the toolbar, and the
learner's saved choices."""

import re
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from tssite.library.api import mam, texts
from tssite.progress.api import LearnerSettings
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

STATIC_JS = Path(__file__).parent / "static" / "web" / "js" / "text-prefs.js"


def chapter_marks(sefer: str, perek: int) -> list[str]:
    found = texts.teamim_chapter(sefer, perek)
    assert found is not None
    return found[1]


class StripTests(SimpleTestCase):
    def verses(self) -> list[str]:
        out: list[str] = []
        for name, sefer in (
            ("neviim_rishonim", "shofetim"),
            ("torah", "bereshit"),
            ("ketuvim", "tehillim"),
        ):
            for chapter in texts.load_teamim_file(name)[sefer].hebrew[:3]:
                out += chapter[:20]
        return out[:50]

    def test_taking_the_teamim_off_changes_only_the_teamim(self) -> None:
        verses = self.verses()
        self.assertEqual(len(verses), 50)
        for verse in verses:
            stripped = mam.strip_teamim(verse)
            removed = [c for c in verse if "\u0591" <= c <= "\u05af"]
            self.assertEqual(sorted(stripped + "".join(removed)), sorted(verse))
            kept = "".join(c for c in verse if not "\u0591" <= c <= "\u05af")
            self.assertEqual(
                stripped, kept
            )  # same letters, vowels, meteg, maqaf, in order
        self.assertTrue(any(mam.strip_teamim(v) != v for v in verses))

    def test_taking_the_vowels_off_leaves_letters_maqaf_and_the_verse_end(self) -> None:
        plain = mam.strip_nikud("וַיְהִי־כֵ֖ן אֱלֹהִ֑ים הָאָֽרֶץ׃")
        self.assertEqual(plain, "ויהי־כן אלהים הארץ׃")

    def test_the_browser_strips_the_same_characters_as_python(self) -> None:
        source = STATIC_JS.read_text("utf-8")
        found = re.search(r"var NIKUD = /\[(.*?)\]/g;", source)
        self.assertIsNotNone(found)
        assert found
        points: set[str] = set()
        for lo, hi in re.findall(
            r"\\u([0-9A-F]{4})(?:-\\u([0-9A-F]{4}))?", found.group(1)
        ):
            points.update(chr(c) for c in range(int(lo, 16), int(hi or lo, 16) + 1))
        self.assertEqual(points, set(mam._NIKUD))  # noqa: SLF001
        self.assertIn("var TEAMIM = /[\\u0591-\\u05AF]/g;", source)


@override_settings(**CDN_STORAGE)
class PerekTextTests(TestCase):
    def get(self, path: str = "/tanach-study/perakim/shofetim/6/") -> str:
        make_recording(
            section="shofetim", section_title="Shofetim", unit="6", audio="/a.mp3"
        )
        return self.client.get(path).content.decode()

    def test_the_hebrew_has_the_teamim_and_a_mark_where_the_text_has_one(self) -> None:
        html = self.get()
        marks = chapter_marks("shofetim", 6)
        self.assertGreater(len([m for m in marks if m != "none"]), 3)
        heb = html.split('id="hebText"')[1].split('id="parText"')[0]
        self.assertEqual(len(re.findall(r'<p class="verse"', heb)), len(marks))
        self.assertEqual(
            re.findall(r'data-mark="(\w+)"', heb), [m for m in marks if m != "none"]
        )
        self.assertEqual(
            heb.count('class="pmark"'), len([m for m in marks if m != "none"])
        )
        self.assertTrue(any("\u0591" <= c <= "\u05af" for c in heb))
        self.assertIn("יְהֹוָה", html)  # the Name in full

    def test_the_marks_are_where_the_masorah_has_them_for_shofetim_6(self) -> None:
        marks = chapter_marks("shofetim", 6)
        self.assertEqual(len(marks), 40)
        self.assertEqual(marks[0], "none")
        self.assertEqual(marks[-1], "petucha")

    def test_the_toolbar_the_whole_perek_block_and_the_credit_are_there(self) -> None:
        html = self.get()
        for needle in (
            'data-pref="teamim"',
            'data-pref="nikud"',
            'data-pref="sections"',
            'data-pref="view"',
            'data-size="xl"',
            "data-perek-view",
            "Miqra according to the Masorah",
            "CC BY-SA 4.0",
            "text-prefs.js",
            "text.css",
        ):
            self.assertIn(needle, html)

    def test_the_whole_perek_block_breaks_paragraphs_at_the_marks_with_hebrew_letter_numbers(
        self,
    ) -> None:
        html = self.get()
        prose = html.split('data-prose="heb"')[1].split('data-prose="eng"')[0]
        marks = chapter_marks("shofetim", 6)
        self.assertEqual(
            prose.count('class="prose-para"'),
            1 + len([m for m in marks[:-1] if m != "none"]),
        )
        self.assertIn('<span class="verse-num" aria-label="Verse 1">א׳</span>', prose)

    def test_the_english_has_every_verse(self) -> None:
        html = self.get()
        eng = html.split('id="engText"')[1]
        self.assertEqual(len(re.findall(r"<b>\d+\. </b>", eng.split("</div>")[0])), 40)

    def test_titled_sections_come_from_sections_json(self) -> None:
        titles = {1: ("The angel calls", "קריאת המלאך"), 11: ("The altar", "")}
        with mock.patch("tssite.library.texts.section_titles", return_value=titles):
            html = self.get()
        self.assertIn("The angel calls", html)
        self.assertIn("קריאת המלאך", html)
        self.assertIn("The altar", html)

    def test_no_titles_by_default(self) -> None:
        self.assertEqual(texts.section_titles("shofetim", 6), {})

    def test_the_html_is_the_same_for_every_visitor(self) -> None:
        make_recording(
            section="shofetim", section_title="Shofetim", unit="6", audio="/a.mp3"
        )
        with override_settings(**GOOGLE_ON):
            anonymous = self.client.get("/tanach-study/perakim/shofetim/6/").content
            learner = make_learner()
            LearnerSettings.objects.create(
                user=learner, text_prefs={"teamim": True, "size": "xl"}
            )
            self.client.force_login(learner)
            signed_in = self.client.get("/tanach-study/perakim/shofetim/6/").content
        self.assertEqual(anonymous, signed_in)

    def test_a_perek_with_no_class_shows_the_same_text(self) -> None:
        html = self.client.get("/tanach-study/perakim/shofetim/7/").content.decode()
        self.assertIn('data-pref="teamim"', html)
        self.assertIn('class="pmark"', html)


@override_settings(**GOOGLE_ON)
class PreferencesEndpointTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()

    def test_signed_out_gets_401(self) -> None:
        self.assertEqual(self.client.get("/accounts/preferences/").status_code, 401)

    def test_saved_choices_round_trip_and_are_never_cached(self) -> None:
        self.client.force_login(self.learner)
        self.assertEqual(
            self.client.get("/accounts/preferences/").json(),
            {"text": None, "ui_language": "en"},
        )
        body = {
            "text": {
                "teamim": True,
                "nikud": True,
                "size": "xl",
                "layout": "stacked",
                "high_contrast": True,
                "sections": True,
                "view": "perek",
                "words": True,
            }
        }
        posted = self.client.post(
            "/accounts/preferences/", body, content_type="application/json"
        )
        self.assertEqual(posted.status_code, 200)
        other = self.client_class()
        other.force_login(self.learner)
        response = other.get("/accounts/preferences/")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response.json(), {**body, "ui_language": "en"})
        self.assertEqual(
            LearnerSettings.objects.get(user=self.learner).text_prefs, body["text"]
        )

    def test_bad_values_are_refused(self) -> None:
        self.client.force_login(self.learner)
        for text in (
            {"size": "huge"},
            {"layout": "diagonal"},
            {"teamim": "yes"},
            {"surprise": 1},
        ):
            with self.subTest(text=text):
                response = self.client.post(
                    "/accounts/preferences/",
                    {"text": text},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.client.post(
                "/accounts/preferences/", {}, content_type="application/json"
            ).status_code,
            400,
        )
        self.assertFalse(LearnerSettings.objects.filter(user=self.learner).exists())

    def test_an_old_or_damaged_store_falls_back_to_the_defaults_per_key(self) -> None:
        LearnerSettings.objects.create(
            user=self.learner, text_prefs={"size": "huge", "teamim": True}
        )
        self.client.force_login(self.learner)
        text = self.client.get("/accounts/preferences/").json()["text"]
        self.assertEqual((text["size"], text["teamim"]), ("m", True))
