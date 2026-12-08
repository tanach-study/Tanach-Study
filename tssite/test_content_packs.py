"""The content packs: the curated Go further CSV and the draft section titles.

They are data for review, so these tests only check that the files are well
formed and that the import command accepts them; they never read the network.
"""

import csv
import io
import json
import re
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from tssite.content.api import ExternalLink, import_links
from tssite.library.api import BOOKS, chapter_count, hebrew_verses, texts
from tssite.management.commands.seed_external_resources import RESOURCES
from tssite.testing import make_recording

LINKS = (
    Path(__file__).parent
    / "content"
    / "data"
    / "go-further"
    / "alex-israel-and-har-etzion.csv"
)
DRAFT_SECTIONS = (
    Path(__file__).parent / "library" / "data" / "drafts" / "sections.draft.json"
)
NACH = {book.key: book for book in BOOKS if book.scope != "torah"}
HEBREW_LETTER = re.compile("[\u05d0-\u05ea]")


def link_rows() -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(LINKS.read_text(encoding="utf-8"))))


class GoFurtherCsvTests(SimpleTestCase):
    def test_every_row_is_a_https_draft_for_a_known_resource_and_place(self) -> None:
        keys = {row[0] for row in RESOURCES}
        rows = link_rows()
        self.assertGreater(len(rows), 700)
        for row in rows:
            where = f"{row['resource']} {row['sefer']} {row['perek']}"
            self.assertIn(row["resource"], keys, where)
            self.assertTrue(row["url"].startswith("https://"), where)
            self.assertEqual(row["status"], "draft", where)
            self.assertEqual(row["language"], "en", where)
            self.assertIn(row["sefer"], NACH, where)
            if row["perek"]:
                self.assertTrue(row["perek"].isdigit(), where)
                self.assertLessEqual(
                    int(row["perek"]), chapter_count(NACH[row["sefer"]]), where
                )
                self.assertGreaterEqual(int(row["perek"]), 1, where)
            self.assertFalse(row["mishna_ref"] or row["daf_ref"], where)

    def test_each_row_has_a_title_and_a_one_or_two_line_synopsis(self) -> None:
        for row in link_rows():
            where = f"{row['url']}"
            self.assertTrue(row["title"].strip(), where)
            self.assertTrue(30 <= len(row["synopsis"]) <= 300, where)
            self.assertNotIn("\n", row["synopsis"], where)

    def test_no_link_is_listed_twice_for_the_same_place(self) -> None:
        places = [
            (r["resource"], r["url"], r["sefer"], r["perek"]) for r in link_rows()
        ]
        self.assertEqual(len(places), len(set(places)))

    def test_there_is_a_podcast_episode_for_most_perakim_of_nach(self) -> None:
        covered = {
            (r["sefer"], r["perek"])
            for r in link_rows()
            if r["resource"] == "alex-israel-podcast" and r["perek"]
        }
        wanted = {
            (key, str(n))
            for key, book in NACH.items()
            for n in range(1, chapter_count(book) + 1)
        }
        self.assertGreaterEqual(len(covered & wanted), 735)
        self.assertEqual(covered - wanted, set())


class GoFurtherImportTests(TestCase):
    def test_the_import_accepts_a_sample_of_the_rows(self) -> None:
        call_command("seed_external_resources", verbosity=0)
        rows = link_rows()
        sample = [
            next(r for r in rows if r["sefer"] == "ruth" and r["perek"] == "1"),
            next(r for r in rows if r["sefer"] == "sephania" and r["perek"] == "2"),
            next(
                r
                for r in rows
                if r["sefer"] == "divre-hayamim-1" and r["perek"] == "19"
            ),
            next(
                r
                for r in rows
                if r["sefer"] == "yehoshua"
                and not r["perek"]
                and r["resource"] == "har-etzion"
            ),
        ]
        for row in sample:
            book = NACH[row["sefer"]]
            make_recording(
                division=book.file,
                section=book.key,
                section_title=book.english,
                unit=row["perek"] or "1",
            )
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=list(sample[0]))
        writer.writeheader()
        writer.writerows(sample)
        report = import_links(out.getvalue(), dry_run=True)
        self.assertEqual(report.problems, [])
        self.assertEqual(report.created, 4)
        self.assertEqual(ExternalLink.objects.count(), 0, "a dry run writes nothing")


class DraftSectionTitlesTests(SimpleTestCase):
    def load(self) -> dict[str, list[dict[str, object]]]:
        data: dict[str, list[dict[str, object]]] = json.loads(
            DRAFT_SECTIONS.read_text(encoding="utf-8")
        )
        return data

    def test_each_perek_starts_at_verse_one_and_the_verses_exist_and_ascend(
        self,
    ) -> None:
        for key, sections in self.load().items():
            sefer, perek = key.split("/")
            self.assertIn(sefer, NACH, key)
            verses = [int(s["verse"]) for s in sections]  # type: ignore[call-overload]
            self.assertEqual(verses[0], 1, key)
            self.assertEqual(verses, sorted(set(verses)), key)
            self.assertLessEqual(verses[-1], len(hebrew_verses(sefer, int(perek))), key)

    def test_every_title_has_english_and_hebrew_and_no_name_of_god(self) -> None:
        for key, sections in self.load().items():
            for section in sections:
                self.assertTrue(str(section["en"]).strip(), key)
                self.assertRegex(str(section["he"]), HEBREW_LETTER, key)
                for text in (str(section["en"]), str(section["he"])):
                    self.assertNotIn("יהוה", text)
                    self.assertNotIn("הקב", text)
                    self.assertNotRegex(text, r"\b(God|Lord|LORD)\b")

    def test_the_drafts_are_not_live_until_a_person_moves_them_to_sections_json(
        self,
    ) -> None:
        self.assertEqual(texts.section_titles("ruth", 1), {})
