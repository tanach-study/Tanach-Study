"""How teachers' names are written, including initials for a missing photo."""

from django.test import SimpleTestCase

from tssite.people.api import initials


class InitialsTests(SimpleTestCase):
    def test_a_plain_name_uses_the_first_and_last_initials(self) -> None:
        self.assertEqual(initials("Abie Shomer"), "AS")
        self.assertEqual(initials("Ezra Dweck"), "ED")

    def test_titles_are_not_part_of_the_monogram(self) -> None:
        self.assertEqual(initials("Mr. Jesse Salem"), "JS")
        self.assertEqual(initials("R. Albert Setton"), "AS")
        self.assertEqual(initials("Rabbi Yitzchak Etshalom"), "YE")
        self.assertEqual(initials("Dr. Sample Teacher"), "ST")

    def test_a_single_word_uses_two_letters(self) -> None:
        self.assertEqual(initials("Heschel"), "HE")
        self.assertEqual(initials("R. Heschel"), "HE")

    def test_an_empty_name_is_blank(self) -> None:
        self.assertEqual(initials(""), "")
