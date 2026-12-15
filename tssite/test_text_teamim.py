import re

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
