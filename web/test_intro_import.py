"""Import of sefer introductions from JSON (spec 31)."""

import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase

from tssite.content.api import BookIntro, Status, import_book_intros
from tssite.library.api import Book
from tssite.testing import make_recording


def _book() -> Book:
    make_recording(
        division="ketuvim",
        section="ruth",
        section_title="Ruth",
        unit="1",
        audio="a/1.mp3",
    )
    return Book.objects.get(slug="ruth")


def _payload(**fields: object) -> str:
    row: dict[str, object] = {
        "book": "ruth",
        "language": "en",
        "summary": "A short summary.",
        "body": "The body of the intro.",
        "timeline": "Days of the Shoftim | The famine",
        "key_people": "Ruth | The Moabite who stays",
        "map_url": "",
    }
    row.update(fields)
    return json.dumps({"intros": [row]})


class ImportBookIntrosTests(TestCase):
    def setUp(self) -> None:
        self.book = _book()

    def test_creates_a_draft_and_ignores_status_in_the_file(self) -> None:
        report = import_book_intros(_payload(status="published"))
        self.assertEqual((report.created, report.updated, report.skipped), (1, 0, 0))
        intro = BookIntro.objects.get()
        self.assertEqual(intro.book, self.book)
        self.assertEqual(intro.language, "en")
        self.assertEqual(intro.summary, "A short summary.")
        self.assertEqual(intro.body, "The body of the intro.")
        self.assertEqual(intro.timeline, "Days of the Shoftim | The famine")
        self.assertEqual(intro.key_people, "Ruth | The Moabite who stays")
        self.assertEqual(intro.status, Status.DRAFT)
        self.assertIsNone(intro.published_at)

    def test_a_second_import_of_the_same_file_is_unchanged(self) -> None:
        import_book_intros(_payload())
        report = import_book_intros(_payload())
        self.assertEqual((report.created, report.updated, report.skipped), (0, 0, 1))
        self.assertTrue(report.skipped_lines[0].endswith("unchanged"))
        self.assertEqual(BookIntro.objects.count(), 1)

    def test_a_changed_body_is_updated(self) -> None:
        import_book_intros(_payload())
        report = import_book_intros(_payload(body="A new body."))
        self.assertEqual((report.created, report.updated, report.skipped), (0, 1, 0))
        self.assertEqual(BookIntro.objects.get().body, "A new body.")
        self.assertEqual(BookIntro.objects.get().status, Status.DRAFT)

    def test_dry_run_writes_nothing(self) -> None:
        report = import_book_intros(_payload(), dry_run=True)
        self.assertEqual((report.created, report.updated, report.skipped), (1, 0, 0))
        self.assertEqual(BookIntro.objects.count(), 0)

    def test_dry_run_of_an_update_writes_nothing(self) -> None:
        import_book_intros(_payload())
        report = import_book_intros(_payload(body="Changed."), dry_run=True)
        self.assertEqual((report.created, report.updated, report.skipped), (0, 1, 0))
        self.assertEqual(BookIntro.objects.get().body, "The body of the intro.")

    def test_publish_sets_status_and_published_at(self) -> None:
        report = import_book_intros(_payload(), publish=True)
        self.assertEqual(report.created, 1)
        intro = BookIntro.objects.get()
        self.assertEqual(intro.status, Status.PUBLISHED)
        self.assertIsNotNone(intro.published_at)
        first_published = intro.published_at
        again = import_book_intros(_payload(), publish=True)
        self.assertEqual(again.skipped, 1)
        self.assertEqual(BookIntro.objects.get().published_at, first_published)

    def test_a_published_intro_is_kept_unless_publish_is_set(self) -> None:
        import_book_intros(_payload(), publish=True)
        report = import_book_intros(_payload(body="A quiet rewrite."))
        self.assertEqual((report.created, report.updated, report.skipped), (0, 0, 1))
        self.assertIn("kept published", report.skipped_lines[0])
        intro = BookIntro.objects.get()
        self.assertEqual(intro.body, "The body of the intro.")
        self.assertEqual(intro.status, Status.PUBLISHED)
        published = import_book_intros(_payload(body="A quiet rewrite."), publish=True)
        self.assertEqual(published.updated, 1)
        self.assertEqual(BookIntro.objects.get().body, "A quiet rewrite.")
        self.assertEqual(BookIntro.objects.get().status, Status.PUBLISHED)

    def test_an_unknown_book_is_skipped(self) -> None:
        report = import_book_intros(_payload(book="no-such-sefer"))
        self.assertEqual((report.created, report.skipped), (0, 1))
        self.assertIn("no book 'no-such-sefer'", report.skipped_lines[0])
        self.assertEqual(BookIntro.objects.count(), 0)

    def test_a_bad_language_is_skipped(self) -> None:
        report = import_book_intros(_payload(language="fr"))
        self.assertEqual(report.skipped, 1)
        self.assertIn("bad language", report.skipped_lines[0])

    def test_an_invalid_map_url_is_skipped(self) -> None:
        report = import_book_intros(_payload(map_url="not a url"))
        self.assertEqual(report.skipped, 1)
        self.assertIn("invalid map_url", report.skipped_lines[0])

    def test_a_valid_map_url_is_stored(self) -> None:
        import_book_intros(_payload(map_url="https://example.org/map"))
        self.assertEqual(BookIntro.objects.get().map_url, "https://example.org/map")

    def test_a_bare_array_is_accepted(self) -> None:
        report = import_book_intros(
            json.dumps([{"book": "ruth", "language": "he", "body": "גוף"}])
        )
        self.assertEqual(report.created, 1)
        self.assertEqual(BookIntro.objects.get().language, "he")
        self.assertEqual(BookIntro.objects.get().body, "גוף")

    def test_a_duplicate_in_the_file_is_skipped(self) -> None:
        text = json.dumps(
            {
                "intros": [
                    {"book": "ruth", "language": "en", "body": "First"},
                    {"book": "ruth", "language": "en", "body": "Second"},
                ]
            }
        )
        report = import_book_intros(text)
        self.assertEqual((report.created, report.skipped), (1, 1))
        self.assertIn("duplicate", report.skipped_lines[0])
        self.assertEqual(BookIntro.objects.get().body, "First")

    def test_invalid_json_raises(self) -> None:
        with self.assertRaises(ValueError) as raised:
            import_book_intros("{")
        self.assertIn("invalid JSON", str(raised.exception))

    def test_a_payload_without_intros_raises(self) -> None:
        with self.assertRaises(ValueError) as raised:
            import_book_intros(json.dumps({"note": "oops"}))
        self.assertIn("intros", str(raised.exception))


class ImportBookIntrosCommandTests(TestCase):
    def setUp(self) -> None:
        _book()

    def test_the_command_creates_drafts_and_dry_run_does_not(self) -> None:
        path = Path(tempfile.mkdtemp()) / "intros.json"
        path.write_text(_payload(), encoding="utf-8")
        out, err = StringIO(), StringIO()
        call_command(
            "import_book_intros", str(path), "--dry-run", stdout=out, stderr=err
        )
        self.assertIn("would create 1", out.getvalue())
        self.assertEqual(BookIntro.objects.count(), 0)
        out, err = StringIO(), StringIO()
        call_command("import_book_intros", str(path), stdout=out, stderr=err)
        self.assertIn("created 1", out.getvalue())
        self.assertEqual(BookIntro.objects.get().status, Status.DRAFT)

    def test_the_command_reports_a_missing_file(self) -> None:
        missing = Path(tempfile.mkdtemp()) / "missing.json"
        with self.assertRaises(CommandError):
            call_command(
                "import_book_intros",
                str(missing),
                stdout=StringIO(),
                stderr=StringIO(),
            )
