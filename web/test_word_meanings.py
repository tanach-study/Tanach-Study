"""Spec 39: tap a Hebrew word for its meaning, and linear English (off until D-14).

The pop-up reads Sefaria's /api/words answer in the browser (web/static/web/js/
lexicon.js); the parsing and the word-picking are plain functions, run here with
node on a trimmed copy of three real answers (web/test_data/sefaria_words.json,
fetched 7 December 2026). Without node on the machine those tests are skipped
(and say so); the pop-up itself was checked by hand in headless Chrome."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, TestCase, override_settings

from tssite.library.api import linear
from tssite.progress.api import TextPrefs, read_prefs
from tssite.testing import GOOGLE_ON, make_learner
from web.test_hebrew_interface import A11yParser

STATIC = Path(__file__).parent / "static/web"
FIXTURE = json.loads(
    (Path(__file__).parent / "test_data/sefaria_words.json").read_text()
)
PEREK = "/tanach-study/perakim/yehoshua/2/"  # a perek with text and no class
WORDS_ON = {"WORD_MEANINGS_ENABLED": True}

NODE = shutil.which("node")


def node(script: str, payload: object) -> object:
    result = subprocess.run(
        [NODE or "node", "-e", script],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


PARSE = (
    f"const L=require({json.dumps(str(STATIC / 'js/lexicon.js'))});"
    "let s='';process.stdin.on('data',c=>s+=c).on('end',()=>"
    "console.log(JSON.stringify(L.parse(JSON.parse(s)))));"
)
WORD_AT = (
    f"const L=require({json.dumps(str(STATIC / 'js/lexicon.js'))});"
    "let s='';process.stdin.on('data',c=>s+=c).on('end',()=>{const a=JSON.parse(s);"
    "console.log(JSON.stringify(L.wordAt(a.text,a.offset)))});"
)


class LexiconParsingTests(SimpleTestCase):
    def setUp(self) -> None:
        if NODE is None:
            self.skipTest("node is not installed, so lexicon.js cannot be run")

    def test_a_noun_gets_its_dictionary_form_and_meanings(self) -> None:
        parsed = node(PARSE, FIXTURE["malak"]["answer"])
        assert isinstance(parsed, dict)
        (entry,) = parsed["entries"]
        self.assertEqual(entry["headword"], "מֲלְאָךְ")
        self.assertEqual(entry["transliteration"], "mălʼâk")
        self.assertEqual(entry["strong"], "4397")
        self.assertEqual(entry["kind"], "noun, masculine")
        self.assertEqual(
            entry["meanings"],
            ["messenger, representative", "messenger", "angel", "the theophanic angel"],
        )

    def test_a_verb_keeps_its_stems(self) -> None:
        parsed = node(PARSE, FIXTURE["vayikhtov"]["answer"])
        assert isinstance(parsed, dict)
        (entry,) = parsed["entries"]
        self.assertEqual(entry["headword"], "כָּתַב")
        self.assertEqual(entry["kind"], "verb")
        self.assertIn("Qal: to decree", entry["meanings"])
        self.assertIn("Niphal: to be written", entry["meanings"])
        self.assertIn("Piel: to continue writing", entry["meanings"])
        self.assertLessEqual(len(entry["meanings"]), 8)

    def test_only_the_short_english_dictionary_is_used(self) -> None:
        # the other dictionaries in the answer (long, in HTML) are left out
        for name in ("malak", "vayikhtov"):
            self.assertEqual(len(FIXTURE[name]["answer"]), 2)
            parsed = node(PARSE, FIXTURE[name]["answer"])
            assert isinstance(parsed, dict)
            self.assertEqual(len(parsed["entries"]), 1)

    def test_a_word_only_the_talmudic_dictionaries_know_has_no_entry(self) -> None:
        parsed = node(PARSE, FIXTURE["jastrow_only"]["answer"])
        self.assertEqual(parsed, {"entries": []})

    def test_nothing_that_is_not_a_list_breaks_it(self) -> None:
        payloads: list[object] = [{"error": "no such word"}, None, "x", [None, 3, {}]]
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertEqual(node(PARSE, payload), {"entries": []})

    def test_html_in_a_meaning_is_removed(self) -> None:
        answer = [
            {
                "parent_lexicon": "BDB Augmented Strong",
                "headword": "x",
                "content": {
                    "senses": [
                        {"definition": "a <b>bold</b> <script>alert(1)</script>word"}
                    ]
                },
            }
        ]
        parsed = node(PARSE, answer)
        assert isinstance(parsed, dict)
        self.assertEqual(parsed["entries"][0]["meanings"], ["a bold alert(1)word"])

    def test_which_word_was_tapped(self) -> None:
        text = "וַיֹּ֥אמֶר אֶת־הַשָּׁמַ֖יִם׃ פ"
        cases = {
            "the first word": (3, "ויאמר"),
            "its last letter": (9, "ויאמר"),
            "the word before a maqaf": (text.index("אֶת"), "את"),
            "the word after a maqaf": (text.index("הַ") + 1, "השמים"),
            "just after a word, at the end of the text": (len(text) - 1, None),
        }
        for name, (offset, expected) in cases.items():
            with self.subTest(name):
                found = node(WORD_AT, {"text": text, "offset": offset})
                if expected is None:
                    self.assertIsNone(found if found is None else None)
                else:
                    assert isinstance(found, dict)
                    self.assertEqual(found["lookup"], expected)
        # a space, or nothing but punctuation, is not a word
        self.assertIsNone(node(WORD_AT, {"text": "  ", "offset": 1}))
        self.assertIsNone(node(WORD_AT, {"text": "׃ ", "offset": 0}))

    def test_the_word_keeps_its_vowels_but_the_lookup_does_not(self) -> None:
        found = node(WORD_AT, {"text": "הַשָּׁמַ֖יִם", "offset": 2})
        assert isinstance(found, dict)
        self.assertEqual(found["lookup"], "השמים")
        self.assertEqual(found["word"], "הַשָּׁמַ֖יִם")


class PopupScriptTests(SimpleTestCase):
    def test_nothing_from_the_answer_is_treated_as_html(self) -> None:
        source = (STATIC / "js/word-popup.js").read_text()
        for banned in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "eval(",
        ):
            self.assertNotIn(banned, source)

    def test_english_definitions_are_left_to_right(self) -> None:
        source = (STATIC / "js/word-popup.js").read_text()
        # the meanings list (English) must not inherit the /he/ page's RTL
        self.assertIn("word-popup-meanings", source)
        self.assertIn("list.dir = 'ltr'", source)
        self.assertIn("item.dir = 'ltr'", source)

    def test_it_caches_in_session_storage_and_asks_sefaria_only(self) -> None:
        source = (STATIC / "js/word-popup.js").read_text()
        self.assertIn("sessionStorage", source)
        self.assertIn("https://www.sefaria.org/api/words/", source)
        self.assertNotIn("localStorage", source)
        self.assertNotIn("document.cookie", source)

    def test_the_connection_is_allowed_by_the_policy(self) -> None:
        from django.conf import settings

        self.assertIn(
            "https://www.sefaria.org", settings.CONTENT_SECURITY_POLICY_REPORT_ONLY
        )
        self.assertNotIn("connect-src", settings.CONTENT_SECURITY_POLICY)


class WordMeaningsPageTests(TestCase):
    def test_off_by_default(self) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertNotIn("data-words-enabled", html)
        self.assertNotIn('data-pref="words"', html)
        self.assertNotIn("word-popup.js", html)
        self.assertNotIn("lexicon.js", html)

    @override_settings(**WORDS_ON)
    def test_on_the_page_has_the_toggle_the_scripts_and_the_book(self) -> None:
        html = self.client.get(PEREK).content.decode()
        self.assertIn('data-pref="words"', html)
        self.assertIn("Tap a word for its meaning", html)
        self.assertIn('data-lexicon-book="Joshua"', html)
        self.assertIn('data-perek="2"', html)
        self.assertIn("web/js/lexicon.js", html)
        self.assertIn("web/js/word-popup.js", html)
        # each verse says which verse it is, so the lookup can be given the verse
        self.assertIn('class="verse" data-verse="1"', html)
        self.assertIn("public", self.client.get(PEREK)["Cache-Control"])

    @override_settings(**WORDS_ON, HEBREW_INTERFACE_ENABLED=True)
    def test_the_labels_come_in_hebrew_on_a_hebrew_page(self) -> None:
        html = self.client.get("/he" + PEREK).content.decode()
        self.assertIn('data-t-loading="מחפש…"', html)
        self.assertIn('data-t-root="צורת המילון"', html)
        english = self.client.get(PEREK).content.decode()
        self.assertIn('data-t-loading="Looking it up…"', english)

    @override_settings(**WORDS_ON)
    def test_the_page_passes_the_automated_accessibility_checks(self) -> None:
        parser = A11yParser()
        parser.feed(self.client.get(PEREK).content.decode())
        self.assertEqual(parser.problems(), [])

    def test_the_choice_is_saved_with_the_other_text_choices(self) -> None:
        self.assertFalse(TextPrefs().words)
        self.assertTrue(read_prefs({"words": True}).words)
        with override_settings(**GOOGLE_ON):
            learner = make_learner()
            self.client.force_login(learner)
            for text, status in (
                ({"words": True}, 200),
                ({"words": "yes"}, 400),
                ({"layout": "linear"}, 200),
                ({"layout": "interlinear"}, 400),
            ):
                with self.subTest(text=text):
                    response = self.client.post(
                        "/accounts/preferences/",
                        {"text": text},
                        content_type="application/json",
                    )
                    self.assertEqual(response.status_code, status)
            self.assertEqual(
                self.client.get("/accounts/preferences/").json()["text"]["layout"],
                "linear",
            )


GLOSSES = {
    "2": {
        "1": [
            [0, "and-sent"],
            [1, "Joshua"],
            [3, "from-Shittim"],
            [99, "past-the-end"],
        ],
        "2": [[0, "and-it-was-told"]],
    }
}


class LinearEnglishTests(TestCase):
    """No translation ships (D-14); these use a made-up file in a temp folder."""

    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, True)
        self.addCleanup(linear.clear_cache)
        linear.clear_cache()

    def write(self, name: str, data: object) -> None:
        (self.directory / f"{name}.json").write_text(json.dumps(data))

    def enabled(self) -> override_settings:
        return override_settings(
            LINEAR_ENGLISH_ENABLED=True, LINEAR_ENGLISH_DIR=str(self.directory)
        )

    def test_the_loader(self) -> None:
        self.write("yehoshua", GLOSSES)
        self.assertTrue(linear.has_linear("yehoshua", self.directory))
        self.assertFalse(linear.has_linear("shofetim", self.directory))
        got = linear.chapter_glosses("yehoshua", 2, self.directory)
        self.assertEqual(got[1][3], "from-Shittim")
        self.assertEqual(linear.chapter_glosses("yehoshua", 3, self.directory), {})

    def test_words_are_matched_by_index_and_a_missing_gloss_is_empty(self) -> None:
        aligned = linear.align("א ב ג ד", {0: "one", 3: "four", 9: "never"})
        self.assertEqual(aligned, [("א", "one"), ("ב", ""), ("ג", ""), ("ד", "four")])

    def test_a_bad_file_or_an_unknown_book_is_no_linear_english(self) -> None:
        (self.directory / "yehoshua.json").write_text("{not json")
        self.write("shofetim", {"1": {"1": [["x", 3]]}})
        self.write("not-a-book", GLOSSES)
        for sefer in ("yehoshua", "shofetim", "not-a-book", "../etc/passwd", ""):
            with self.subTest(sefer=sefer):
                self.assertFalse(linear.has_linear(sefer, self.directory))
                self.assertEqual(linear.chapter_glosses(sefer, 2, self.directory), {})

    def test_off_by_default_even_with_a_file(self) -> None:
        self.write("yehoshua", GLOSSES)
        with override_settings(LINEAR_ENGLISH_DIR=str(self.directory)):
            html = self.client.get(PEREK).content.decode()
        self.assertNotIn("linearText", html)
        self.assertNotIn('data-pref="linear"', html)

    def test_hidden_unless_the_book_has_gloss_data(self) -> None:
        with self.enabled():
            html = self.client.get(PEREK).content.decode()
        self.assertNotIn("linearText", html)
        self.assertNotIn("data-linear", html)
        self.assertNotIn('data-pref="linear"', html)

    def test_with_data_the_hebrew_words_have_their_glosses_under_them(self) -> None:
        self.write("yehoshua", GLOSSES)
        with self.enabled():
            response = self.client.get(PEREK)
        html = response.content.decode()
        self.assertIn('data-pref="linear"', html)
        self.assertIn(" data-linear>", html)
        block = html[html.index('id="linearText"') :]
        block = block[: block.index("</div>")]
        self.assertIn('<span class="lw-en" lang="en" dir="ltr">and-sent</span>', block)
        self.assertIn(
            '<span class="lw-en" lang="en" dir="ltr">from-Shittim</span>', block
        )
        # a word with no gloss still shows, with an empty line under it
        self.assertIn('<span class="lw-en" lang="en" dir="ltr"></span>', block)
        # words past the end of the verse are ignored, and a verse with one gloss works
        self.assertNotIn("past-the-end", html)
        self.assertIn("and-it-was-told", block)
        # the Hebrew of each word is he-text, so טעמים and vowels apply to it too
        self.assertIn('<span class="lw-he he-text">', block)
        # still one cached page
        self.assertIn("public", response["Cache-Control"])

    def test_the_other_perakim_of_the_book_are_untouched(self) -> None:
        self.write("yehoshua", GLOSSES)
        with self.enabled():
            html = self.client.get("/tanach-study/perakim/yehoshua/3/").content.decode()
        self.assertNotIn("linearText", html)
        self.assertNotIn('data-pref="linear"', html)

    def test_the_page_with_linear_english_passes_the_accessibility_checks(self) -> None:
        self.write("yehoshua", GLOSSES)
        with self.enabled():
            parser = A11yParser()
            parser.feed(self.client.get(PEREK).content.decode())
        self.assertEqual(parser.problems(), [])

    def test_the_script_falls_back_to_hebrew_where_there_is_none(self) -> None:
        script = (STATIC / "js/text-prefs.js").read_text()
        self.assertIn("'linear'", script)
        self.assertIn('[data-language-variant="lin"]', script)
        self.assertIn("lin: ", script.replace("linear: 'lin'", "lin: "))
