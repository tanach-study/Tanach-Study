import re
from pathlib import Path

from django.test import SimpleTestCase

from tssite.library.api import sefaria, texts
from tssite.library.schemas import tanach_sources

TEAMIM = re.compile("[֑-֯]")
NIKUD = re.compile("[ְ-ׇֽֿׁׂׅׄ]")
MARKUP = re.compile(r"<[^>]+>|&\w+;")


class TanachTextFileTests(SimpleTestCase):
    def test_every_book_has_hebrew_with_vowels_and_teamim_and_english(self) -> None:
        for division, books in sefaria.BOOKS.items():
            loaded = texts.load_text_file("tanach", division)
            self.assertEqual(list(loaded), list(books), division)
            for slug, book in loaded.items():
                self.assertEqual(
                    [len(c) for c in book.hebrew],
                    [len(c) for c in book.english],
                    slug,
                )
                verses = [v for chapter in book.hebrew for v in chapter]
                marked = sum(bool(TEAMIM.search(v)) for v in verses)
                self.assertGreater(marked, len(verses) * 0.9, slug)
                self.assertTrue(all(NIKUD.search(v) for v in verses[:5]), slug)
                for verse in verses + [v for c in book.english for v in c]:
                    self.assertFalse(MARKUP.search(verse), (slug, verse))

    def test_the_opening_verse(self) -> None:
        book = texts.load_text_file("tanach", "torah")["bereshit"]
        hebrew = book.hebrew[0][0]
        self.assertTrue(TEAMIM.search(hebrew))
        letters = re.sub("[\u0591-\u05c2]", "", hebrew)
        self.assertEqual(letters, "בראשית ברא אלהים את השמים ואת הארץ׃")
        self.assertEqual(
            book.english[0][0], "In the beginning God created the heaven and the earth."
        )

    def test_the_sources_record_covers_every_file_and_book(self) -> None:
        record = tanach_sources()
        self.assertEqual(list(record.files), list(sefaria.BOOKS))
        for division, books in sefaria.BOOKS.items():
            source = record.files[division]
            self.assertEqual(source.hebrew.version_title, sefaria.HEBREW_VERSION)
            self.assertEqual(source.hebrew.license, "CC-BY-SA")
            self.assertEqual(source.english.license, "Public Domain")
            for version in (source.hebrew, source.english):
                self.assertEqual(list(version.books), list(books))
                for book in version.books.values():
                    self.assertTrue(
                        book.export_url.startswith(
                            "https://storage.googleapis.com/sefaria-export/json/Tanakh/"
                        )
                    )

    def test_mishna_is_unchanged(self) -> None:
        from tssite.library.schemas import DATA_DIR, book_texts

        name = sorted((DATA_DIR / "mishna").glob("*.json"))[0].stem
        self.assertEqual(
            texts.load_text_file("mishna", name), book_texts("mishna", name)
        )


class CleaningTests(SimpleTestCase):
    def test_hebrew_keeps_the_marks_and_loses_the_markup(self) -> None:
        raw = (
            'וַיֹּ֣אמֶר&nbsp;<span class="mam-spi-pe">{פ}</span> שִׁבְעִ֣ים&thinsp;'
            "<small>׀</small>&thinsp;מְלָכִ֡ים"
        )
        self.assertEqual(sefaria.clean_hebrew(raw), "וַיֹּ֣אמֶר שִׁבְעִ֣ים ׀ מְלָכִ֡ים")

    def test_hebrew_reads_the_qere(self) -> None:
        raw = (
            'a <span class="mam-kq"><span class="mam-kq-k">(כתיב)</span>'
            '<span class="mam-kq-q">[קרי]</span></span> b'
        )
        self.assertEqual(sefaria.clean_hebrew(raw), "a קרי b")

    def test_footnotes_are_dropped(self) -> None:
        raw = (
            'word<sup class="footnote-marker">a</sup><i class="footnote">note</i> next'
        )
        self.assertEqual(sefaria.clean_hebrew(raw), "word next")

    def test_english_line_breaks_become_spaces(self) -> None:
        self.assertEqual(
            sefaria.clean_english("One,<br>two <small>[three]</small>"),
            "One, two [three]",
        )

    def test_english_quotes_and_lost_spaces_are_repaired(self) -> None:
        self.assertEqual(
            sefaria.clean_english("\u2019Arise, go.\u2019"), "\u2018Arise, go.\u2019"
        )
        self.assertEqual(
            sefaria.clean_english("He said, \u2019Go.\u2019"),
            "He said, \u2018Go.\u2019",
        )
        self.assertEqual(
            sefaria.clean_english("like hinds\u2019feet"), "like hinds\u2019 feet"
        )
        self.assertEqual(
            sefaria.clean_english("it\u2019And he said"), "it\u2019 And he said"
        )

    def test_possessives_are_left_alone(self) -> None:
        for text in ("God\u2019s house", "the LORD\u2019S land", "Jacob\u2019s sons"):
            self.assertEqual(sefaria.clean_english(text), text)

    def test_shipped_english_is_repaired(self) -> None:
        for division in (
            "torah",
            "neviim_rishonim",
            "neviim_aharonim",
            "tere_assar",
            "ketuvim",
        ):
            for name, book in texts.load_text_file("tanach", division).items():
                for chapter in book.english:
                    for verse in chapter:
                        self.assertEqual(sefaria.repair_quotes(verse), verse, name)


class StripTests(SimpleTestCase):
    SAMPLE = "שִׁבְעִ֣ים ׀ מְלָכִ֡ים הָאָֽרֶץ׃ בֶּן־שְׁבַֽע"

    def test_teamim_off_keeps_the_vowels_and_removes_every_cantillation_mark(
        self,
    ) -> None:
        plain = texts.strip_teamim(self.SAMPLE)
        self.assertEqual(plain, "שִׁבְעִים מְלָכִים הָאָרֶץ׃ בֶּן־שְׁבַע")
        for mark in ("\u0591", "\u0598", "\u05af", "\u05bd", "\u05c0", "\u034f"):
            self.assertNotIn(mark, plain)
        for kept in (
            "\u05b0",
            "\u05b4",
            "\u05b8",
            "\u05bc",
            "\u05c1",
            "\u05be",
            "\u05c3",
        ):
            self.assertIn(kept, plain)

    def test_nothing_but_vowels_and_punctuation_is_left_across_the_whole_tanakh(
        self,
    ) -> None:
        allowed_marks = set("\u05be\u05c3\u05c6\u2014 ")
        for division in sefaria.BOOKS:
            for book in texts.load_text_file("tanach", division).values():
                for chapter in book.hebrew:
                    for verse in chapter:
                        plain = texts.strip_teamim(verse)
                        self.assertFalse(re.search(texts.TEAMIM_PATTERN, plain), plain)
                        self.assertNotIn("  ", plain)
                        bare = texts.strip_nikud(verse)
                        left = {c for c in bare if not "\u05d0" <= c <= "\u05ea"}
                        self.assertLessEqual(left, allowed_marks, bare)

    def test_the_page_script_removes_the_same_characters(self) -> None:
        source = (
            Path(__file__).resolve().parents[1] / "web/static/web/js/text-prefs.js"
        ).read_text(encoding="utf-8")
        teamim = re.search(r"var TEAMIM = /(.*)/g;", source)
        nikud = re.search(r"var NIKUD = /(.*)/g;", source)
        assert teamim is not None
        assert nikud is not None
        self.assertEqual(
            teamim.group(1).lower(),
            texts.TEAMIM_PATTERN.encode("unicode_escape").decode().lower(),
        )
        self.assertEqual(
            nikud.group(1).lower(),
            texts.NIKUD_PATTERN.encode("unicode_escape").decode().lower(),
        )
