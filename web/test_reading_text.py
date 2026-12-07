"""Spec 34: the text with טעמים, the preferences model and the release 5 tables."""

import io
import json
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

from tssite.library.api import BOOKS, DATA_DIR, mam, texts
from tssite.media.api import TeamimReading
from tssite.progress.api import ContinuousPlayback, LearnerSettings, read_prefs
from tssite.testing import make_learner, make_recording

GENESIS_1_1 = "בְּרֵאשִׁ֖ית בָּרָ֣א אֱלֹהִ֑ים אֵ֥ת הַשָּׁמַ֖יִם וְאֵ֥ת הָאָֽרֶץ׃"


class CleanVerseTests(SimpleTestCase):
    def test_a_plain_verse_is_unchanged(self) -> None:
        verse = mam.clean_verse(GENESIS_1_1)
        self.assertEqual(verse.text, GENESIS_1_1)
        self.assertEqual(verse.mark, "none")

    def test_the_paragraph_mark_is_taken_out_and_kept(self) -> None:
        raw = 'וַיְהִי־כֵֽן׃&nbsp;<span class="mam-spi-pe">{פ}</span><br>'
        self.assertEqual(mam.clean_verse(raw).text, "וַיְהִי־כֵֽן׃")
        self.assertEqual(mam.clean_verse(raw).mark, "petucha")
        raw = 'וַיְהִי־כֵֽן׃&nbsp;<span class="mam-spi-samekh">{ס}</span>'
        self.assertEqual(mam.clean_verse(raw).mark, "setuma")

    def test_ketiv_and_qere_keep_the_qere_in_the_text(self) -> None:
        raw = (
            'וְשָׁ֥ב <span class="mam-kq"><span class="mam-kq-k">(שבותם)</span> '
            '<span class="mam-kq-q">[שְׁבִיתָֽם]</span></span>׃'
        )
        verse = mam.clean_verse(raw)
        self.assertEqual(verse.text, "וְשָׁ֥ב שְׁבִיתָֽם׃")
        self.assertEqual(verse.ketiv_qere, (("שבותם", "שְׁבִיתָֽם"),))

    def test_a_mark_inside_the_verse_is_kept_by_word_and_does_not_end_the_verse(
        self,
    ) -> None:
        raw = 'וַיִּשְׁמַע יִשְׂרָאֵ֑ל׃&nbsp;<span class="mam-spi-pe">{פ}</span><br>וַיִּֽהְיוּ בְנֵֽי־יַעֲקֹב׃'
        verse = mam.clean_verse(raw)
        self.assertEqual(verse.text, "וַיִּשְׁמַע יִשְׂרָאֵ֑ל׃ וַיִּֽהְיוּ בְנֵֽי־יַעֲקֹב׃")
        self.assertEqual(verse.inner, ((2, "petucha"),))
        self.assertEqual(verse.mark, "none")

    def test_a_mark_inside_and_one_at_the_end_are_both_kept(self) -> None:
        raw = (
            'אֶחָד&nbsp;<span class="mam-spi-samekh">{ס}</span> שְׁנַיִם'
            '&nbsp;<span class="mam-spi-pe">{פ}</span><br>'
        )
        verse = mam.clean_verse(raw)
        self.assertEqual(
            (verse.text, verse.inner, verse.mark),
            ("אֶחָד שְׁנַיִם", ((1, "setuma"),), "petucha"),
        )

    def test_a_ketiv_with_no_qere_is_not_read_and_a_qere_with_no_ketiv_is(self) -> None:
        written = mam.clean_verse("כִּֽי־(אם)־אַמְנוֹן וְ(ידרך) הַדֹּרֵךְ")
        self.assertEqual(written.text, "כִּֽי־אַמְנוֹן וְ הַדֹּרֵךְ")
        self.assertEqual(written.ketiv_qere, (("אם", ""), ("ידרך", "")))
        read = mam.clean_verse("אֲשֶׁר־תֹּאמְרִי [אֵלַי] אֶעֱשֶׂה")
        self.assertEqual(read.text, "אֲשֶׁר־תֹּאמְרִי אֵלַי אֶעֱשֶׂה")
        self.assertEqual(read.ketiv_qere, (("", "אֵלַי"),))

    def test_the_qere_may_come_before_the_ketiv(self) -> None:
        raw = (
            'אֶת־<span class="mam-kq"><span class="mam-kq-q">[יְע֥וּשׁ]</span> '
            '<span class="mam-kq-k">(יעיש)</span></span> וְאֶת־יַעְלָ֖ם'
        )
        verse = mam.clean_verse(raw)
        self.assertEqual(verse.text, "אֶת־יְע֥וּשׁ וְאֶת־יַעְלָ֖ם")
        self.assertEqual(verse.ketiv_qere, (("יעיש", "יְע֥וּשׁ"),))

    def test_footnotes_and_tags_go_but_paseq_and_maqaf_stay(self) -> None:
        raw = (
            "אֵ֚ת&thinsp;<small>׀</small>&thinsp;הָאֲנָשִׁ֣ים־בְּשֵׁמֹֽת"
            '<sup class="footnote-marker">*</sup><i class="footnote">(הערה)</i>׃'
        )
        self.assertEqual(mam.clean_verse(raw).text, "אֵ֚ת ׀ הָאֲנָשִׁ֣ים־בְּשֵׁמֹֽת׃")

    def test_strip_teamim_keeps_vowels_meteg_and_maqaf(self) -> None:
        stripped = mam.strip_teamim("וַיְהִי־כֵ֖ן אֱלֹהִ֑ים הָאָֽרֶץ׃")
        self.assertEqual(stripped, "וַיְהִי־כֵן אֱלֹהִים הָאָֽרֶץ׃")
        self.assertFalse(any("\u0591" <= c <= "\u05af" for c in stripped))
        self.assertIn("\u05bd", stripped)  # the meteg stays


class MamDataTests(SimpleTestCase):
    def test_every_perek_has_the_verse_count_of_the_existing_text(self) -> None:
        perakim = 0
        for book in BOOKS:
            ours = texts.load_text_file("tanach", book.file)[book.key].hebrew
            new = texts.load_teamim_file(book.file)[book.key]
            self.assertEqual(len(new.hebrew), len(ours), book.key)
            self.assertEqual(len(new.marks), len(ours), book.key)
            for chapter, (mine, theirs) in enumerate(
                zip(ours, new.hebrew, strict=True)
            ):
                self.assertEqual(len(theirs), len(mine), f"{book.key} {chapter + 1}")
                self.assertEqual(len(new.marks[chapter]), len(mine))
                perakim += 1
        self.assertEqual(perakim, 929)

    def test_the_text_keeps_its_teamim_exactly(self) -> None:
        genesis = texts.load_teamim_file("torah")["bereshit"]
        # the same letters, vowels and marks (the order of marks on a letter may differ)
        self.assertEqual(sorted(genesis.hebrew[0][0]), sorted(GENESIS_1_1))
        everything = "".join(
            verse
            for name in (
                "torah",
                "neviim_rishonim",
                "neviim_aharonim",
                "tere_assar",
                "ketuvim",
            )
            for book in texts.load_teamim_file(name).values()
            for chapter in book.hebrew
            for verse in chapter
        )
        self.assertGreater(sum("\u0591" <= c <= "\u05af" for c in everything), 100_000)
        self.assertNotIn("<", everything)
        self.assertNotIn("&", everything)
        self.assertNotIn("{", everything)
        for stray in "[]()־־":
            self.assertNotIn(
                stray, everything.replace("־", "x") if stray == "־" else everything
            )

    def test_paragraph_marks_are_where_the_text_has_them(self) -> None:
        genesis = texts.load_teamim_file("torah")["bereshit"]
        self.assertEqual(genesis.marks[0][4], "petucha")  # Bereshit 1:5
        self.assertEqual(genesis.marks[0][0], "none")
        total = sum(
            m != "none"
            for book in texts.load_teamim_file("torah").values()
            for chapter in book.marks
            for m in chapter
        )
        self.assertGreater(total, 500)

    def test_marks_inside_a_verse_are_kept_for_genesis_35_22(self) -> None:
        genesis = texts.load_teamim_file("torah")["bereshit"]
        self.assertEqual(genesis.inner_marks["35:22"], [(13, "petucha")])
        self.assertEqual(genesis.marks[34][21], "none")
        # the two halves of the verse are one string with a single space between them
        words = genesis.hebrew[34][21].split()
        self.assertEqual(words[12][-1], "׃")
        self.assertNotIn("  ", genesis.hebrew[34][21])
        for name in ("torah", "neviim_rishonim", "ketuvim"):
            for book in texts.load_teamim_file(name).values():
                for key, marks in book.inner_marks.items():
                    chapter, verse = (int(n) for n in key.split(":"))
                    count = len(book.hebrew[chapter - 1][verse - 1].split())
                    self.assertTrue(all(0 < at < count for at, _kind in marks), key)

    def test_ketiv_and_qere_pairs_are_kept(self) -> None:
        tzefania = texts.load_teamim_file("tere_assar")["sephania"]
        self.assertEqual(tzefania.ketiv_qere["2:7"][0][0], "שבותם")

    def test_the_licence_and_credit_are_beside_the_data(self) -> None:
        licence = (DATA_DIR / "tanach_teamim" / "LICENSE.md").read_text("utf-8")
        self.assertIn("CC BY-SA 4.0", licence)
        self.assertIn("Miqra according to the Masorah", licence)

    def test_the_data_is_not_too_big_to_keep_in_the_repository(self) -> None:
        size = sum(
            f.stat().st_size for f in (DATA_DIR / "tanach_teamim").glob("*.json")
        )
        self.assertLess(size, 30_000_000)


class ImportCommandTests(SimpleTestCase):
    def raw_from_existing_text(self, drop_a_verse: bool) -> object:
        def fetch(book: object) -> list[list[str]]:
            chapters = texts.load_text_file("tanach", getattr(book, "file"))[  # noqa: B009
                getattr(book, "key")  # noqa: B009
            ].hebrew
            chapters = [list(chapter) for chapter in chapters]
            if drop_a_verse and getattr(book, "key") == "bereshit":  # noqa: B009
                chapters[0] = chapters[0][:-1]
            return chapters

        return fetch

    def test_the_import_writes_929_perakim(self) -> None:
        import tempfile

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch(
                "tssite.management.commands.import_mam_text.fetch",
                self.raw_from_existing_text(False),
            ):
                call_command("import_mam_text", out=Path(folder), stdout=out)
            written = json.loads((Path(folder) / "torah.json").read_text("utf-8"))
        self.assertIn("929 perakim written", out.getvalue())
        self.assertEqual(len(written["bereshit"]["hebrew"]), 50)

    def test_a_verse_count_difference_fails_loudly_and_writes_nothing(self) -> None:
        import tempfile

        err = io.StringIO()
        with tempfile.TemporaryDirectory() as folder:
            with (
                mock.patch(
                    "tssite.management.commands.import_mam_text.fetch",
                    self.raw_from_existing_text(True),
                ),
                self.assertRaises(CommandError),
            ):
                call_command("import_mam_text", out=Path(folder), stderr=err)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertIn("bereshit 1: 30 verses, ours 31", err.getvalue())


class TextPrefsTests(SimpleTestCase):
    def test_defaults(self) -> None:
        prefs = read_prefs({})
        self.assertFalse(prefs.teamim)
        self.assertTrue(prefs.nikud)
        self.assertEqual((prefs.size, prefs.layout), ("m", "hebrew"))
        self.assertFalse(prefs.high_contrast)

    def test_good_values_are_kept_and_bad_ones_fall_back(self) -> None:
        prefs = read_prefs(
            {"teamim": True, "size": "huge", "layout": "stacked", "x": 1}
        )
        self.assertTrue(prefs.teamim)
        self.assertEqual(prefs.size, "m")
        self.assertEqual(prefs.layout, "stacked")

    def test_something_that_is_not_an_object_gives_the_defaults(self) -> None:
        self.assertEqual(read_prefs("nonsense"), read_prefs({}))
        self.assertEqual(read_prefs(None), read_prefs({}))


class ReleaseFiveTablesTests(TestCase):
    def test_learner_settings_have_the_new_defaults(self) -> None:
        learner = make_learner()
        row = LearnerSettings.objects.create(user=learner)
        row.refresh_from_db()
        self.assertEqual(row.ui_language, "en")
        self.assertEqual(row.text_prefs, {})

    def test_one_continuous_position_per_learner_and_it_goes_with_them(self) -> None:
        learner = make_learner()
        reading = TeamimReading.objects.create(recording=make_recording())
        ContinuousPlayback.objects.create(
            user=learner, reading=reading, position_seconds=12.5
        )
        saved = ContinuousPlayback.objects.get(user=learner)
        self.assertEqual((saved.scope, saved.position_seconds), ("all", 12.5))
        reading.delete()
        saved.refresh_from_db()
        self.assertIsNone(saved.reading)
        learner.delete()
        self.assertFalse(ContinuousPlayback.objects.exists())
