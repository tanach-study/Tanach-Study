import re

from django.test import SimpleTestCase

from tssite.library.api import texts

TEAMIM = re.compile("[֑-֯]")
NIKUD = re.compile("[ְ-ׇֽֿׁׂׅׄ]")
CONSONANTS = re.compile("[^א-ת]")


class TeamimTextTests(SimpleTestCase):
    def test_every_tanach_file_loads_with_teamim(self) -> None:
        for name in (
            "torah",
            "neviim_rishonim",
            "neviim_aharonim",
            "tere_assar",
            "ketuvim",
        ):
            books = texts.load_text_file("tanach", name)
            marked = sum(
                bool(TEAMIM.search(verse))
                for book in books.values()
                for chapter in book.hebrew
                for verse in chapter
            )
            self.assertGreater(marked, 100, name)

    def test_the_hebrew_has_vowels_and_teamim_and_the_english_is_kept(self) -> None:
        book = texts.load_text_file("tanach", "torah")["bereshit"]
        first = book.hebrew[0][0]
        self.assertTrue(TEAMIM.search(first))
        self.assertTrue(NIKUD.search(first))
        self.assertEqual(len(book.hebrew), len(book.english))
        self.assertIn("God", book.english[0][0])

    def test_the_letters_are_the_same_as_the_sefaria_text(self) -> None:
        # The two editions agree on the letters of the opening verse
        from tssite.library.schemas import book_texts

        sefaria = book_texts("tanach", "torah")["bereshit"].hebrew[0][0]
        marked = texts.load_text_file("tanach", "torah")["bereshit"].hebrew[0][0]
        self.assertEqual(CONSONANTS.sub("", sefaria), CONSONANTS.sub("", marked))

    def test_mishna_is_unchanged(self) -> None:
        from tssite.library.schemas import DATA_DIR, book_texts

        name = sorted((DATA_DIR / "mishna").glob("*.json"))[0].stem
        self.assertEqual(
            texts.load_text_file("mishna", name), book_texts("mishna", name)
        )
