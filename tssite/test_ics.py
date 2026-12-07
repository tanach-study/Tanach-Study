"""Spec 24: the text rules of the calendar (ICS) feed."""

from django.test import SimpleTestCase

from tssite.feeds.ics import escape, fold


class IcsTextTests(SimpleTestCase):
    def test_text_values_are_escaped(self) -> None:
        self.assertEqual(escape("a, b; c\\d\ne"), "a\\, b\\; c\\\\d\\ne")

    def test_long_lines_fold_at_75_octets_without_splitting_a_letter(self) -> None:
        line = "SUMMARY:" + "יהושע ג׳ · Yehoshua 3; " * 8
        folded = fold(line)
        parts = folded.split("\r\n")
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p.encode()) <= 75 for p in parts))
        self.assertTrue(all(p.startswith(" ") for p in parts[1:]))
        self.assertEqual("".join(p[1:] if i else p for i, p in enumerate(parts)), line)
        self.assertEqual(fold("short"), "short")
