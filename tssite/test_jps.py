from django.test import SimpleTestCase

from tssite.library import texts
from tssite.library.schemas import BookText


class CleanJpsTests(SimpleTestCase):
    """The Sefaria export of JPS 1917 is repaired for display; no word changes."""

    def test_opening_quote(self) -> None:
        self.assertEqual(texts.clean_jps("’Arise, go.’"), "‘Arise, go.’")
        self.assertEqual(texts.clean_jps("He said, ’Go.’"), "He said, ‘Go.’")

    def test_lost_spaces(self) -> None:
        self.assertEqual(texts.clean_jps("his fathers’houses"), "his fathers’ houses")
        self.assertEqual(texts.clean_jps("it’And he said"), "it’ And he said")

    def test_possessives_are_left_alone(self) -> None:
        for text in ("God’s house", "the LORD’S land", "Jacob’s sons"):
            self.assertEqual(texts.clean_jps(text), text)

    def test_markup_and_whitespace(self) -> None:
        self.assertEqual(
            texts.clean_jps("wroth!<br><small>[Turn us, O Lord.]</small>"),
            "wroth! [Turn us, O Lord.]",
        )
        self.assertEqual(
            texts.clean_jps("holy ones;  For \t there "), "holy ones; For there"
        )

    def test_chapter_lines(self) -> None:
        book = BookText(hebrew=[["a"]], english=[["’Hi’"]])
        self.assertEqual(texts.jps_chapter_lines(book, 0), ["‘Hi’"])
        self.assertEqual(texts.jps_chapter_lines(book, 5), [])

    def test_shipped_text_is_clean(self) -> None:
        """Every verse of every Tanach book comes out without markup or stray marks."""
        for group in (
            "torah",
            "neviim_rishonim",
            "neviim_aharonim",
            "tere_assar",
            "ketuvim",
        ):
            for name, book in texts.load_text_file("tanach", group).items():
                for chapter in book.english:
                    for verse in chapter:
                        out = texts.clean_jps(verse)
                        self.assertNotRegex(out, r"<|>|\t|  ", f"{name}: {out}")
                        self.assertNotRegex(out, r"\s’\w", f"{name}: {out}")
                        self.assertNotRegex(out, r"s’[a-z]{2}", f"{name}: {out}")

    def test_credit(self) -> None:
        self.assertIn("1917", texts.english_credit("yonah", "1"))
        self.assertIn("not JPS", texts.english_credit("eichah", "1"))
        self.assertIn("1917", texts.english_credit("eichah", "2"))
