"""Release 7 foundation (spec 46): the tables, the pilot import and search
inside the classes (Track B, N3)."""

import io
import json
from pathlib import Path

from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase

from tssite.media.api import Recording, TeamimReading
from tssite.people.api import Teacher
from tssite.testing import make_recording
from tssite.transcripts.api import (
    PasukMarker,
    RecordingChapter,
    ShiurNote,
    Transcript,
    TranscriptSegment,
    TranscriptStatus,
    WordTiming,
    clock,
    import_transcripts,
    language_of,
    query_words,
    read_files,
    search_form,
    search_transcripts,
    verse_words,
    vtt_time,
)

FIXTURE = Path(__file__).parent / "transcripts" / "test_data" / "shofetim-06.json"
SHOFETIM_6 = "archives/Neviim Rishonim/Shofetim/shofetim-6.mp3"


def shofetim_6(audio: str | None = SHOFETIM_6) -> Recording:
    teacher = Teacher.objects.create(title="Rabbi", fname="Joey", lname="Mizrachi")
    return make_recording(
        section="shofetim",
        section_title="Shofetim",
        unit="6",
        teacher=teacher,
        audio=audio,
    )


def load(path: Path = FIXTURE) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


class TextTests(SimpleTestCase):
    def test_language_of_a_line(self) -> None:
        self.assertEqual(language_of("וגדעון בנו חבט חטים"), "he")
        self.assertEqual(language_of("Gideon is threshing"), "en")
        self.assertEqual(language_of("The angel says ה׳ עמך"), "mixed")
        self.assertEqual(language_of("…"), "en")

    def test_search_form_drops_marks_and_case(self) -> None:
        self.assertEqual(search_form("וַיְהִ֗י"), "ויהי")
        self.assertEqual(search_form("כָּל־הָעָם"), "כל העם")
        self.assertEqual(search_form("Gideon, the WINEPRESS!"), "gideon the winepress")
        self.assertEqual(search_form("פרק ו׳"), "פרק ו")

    def test_verse_words_counts_a_maqaf_pair_as_one(self) -> None:
        words = verse_words("וַיֹּ֥אמֶר כָּל־הָעָ֖ם ׀ אָמֵ֑ן פ")
        self.assertEqual(len(words), 3)
        self.assertEqual(words[1], "כָּל־הָעָ֖ם")

    def test_clocks(self) -> None:
        self.assertEqual(clock(754_900), "12:34")
        self.assertEqual(clock(3_723_000), "1:02:03")
        self.assertEqual(vtt_time(62_345), "00:01:02.345")

    def test_aliases_join_spellings(self) -> None:
        words = query_words("Goliath")
        self.assertIn("גלית", words[0])


class TableTests(TestCase):
    def test_deleting_a_recording_removes_everything_tied_to_it(self) -> None:
        recording = shofetim_6()
        reading = TeamimReading.objects.create(recording=recording)
        book = recording.part.unit.book
        transcript = Transcript.objects.create(recording=recording)
        TranscriptSegment.objects.create(
            transcript=transcript, index=0, start_ms=0, end_ms=5000, text="a"
        )
        WordTiming.objects.create(
            reading=reading,
            book=book,
            chapter=6,
            verse=11,
            word_index=0,
            start_ms=0,
            end_ms=300,
        )
        PasukMarker.objects.create(
            recording=recording, book=book, chapter=6, verse=11, start_ms=1000
        )
        RecordingChapter.objects.create(recording=recording, start_ms=0, title_en="x")
        ShiurNote.objects.create(recording=recording, body="1\n2\n3\n4\n5")
        recording.delete()
        for model in (
            Transcript,
            TranscriptSegment,
            WordTiming,
            PasukMarker,
            RecordingChapter,
            ShiurNote,
        ):
            self.assertFalse(model.objects.exists(), model.__name__)

    def test_defaults_are_hidden_drafts(self) -> None:
        transcript = Transcript.objects.create(recording=shofetim_6())
        transcript.refresh_from_db()
        self.assertEqual(transcript.status, TranscriptStatus.MACHINE)
        marker = PasukMarker.objects.create(
            recording=transcript.recording,
            book=transcript.recording.part.unit.book,
            chapter=6,
            verse=1,
            start_ms=0,
        )
        self.assertEqual(marker.status, "suggested")

    def test_the_previous_release_can_still_insert(self) -> None:
        # The old code knows none of the new columns: the database fills them
        recording = shofetim_6()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_transcript (recording_id) VALUES (%s)",
                [recording.id],
            )
            transcript = Transcript.objects.get(recording=recording)
            cursor.execute(
                "INSERT INTO tssite_transcriptsegment"
                ' (transcript_id, "index", start_ms, end_ms, text)'
                " VALUES (%s, 0, 0, 10, 'x')",
                [transcript.id],
            )
        transcript.refresh_from_db()
        self.assertEqual(transcript.status, "machine")
        self.assertEqual(transcript.pipeline, "manual")
        segment = transcript.segments.get()
        self.assertEqual((segment.language, segment.search_text), ("mixed", ""))

    def test_a_line_number_is_unique_in_a_transcript(self) -> None:
        transcript = Transcript.objects.create(recording=shofetim_6())
        TranscriptSegment.objects.create(
            transcript=transcript, index=0, start_ms=0, end_ms=1, text="a"
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            TranscriptSegment.objects.create(
                transcript=transcript, index=0, start_ms=2, end_ms=3, text="b"
            )

    def test_saving_a_line_keeps_its_search_form(self) -> None:
        transcript = Transcript.objects.create(recording=shofetim_6())
        segment = TranscriptSegment.objects.create(
            transcript=transcript, index=0, start_ms=0, end_ms=1, text="Gidon"
        )
        segment.text = "Gideon בַּגַּת"
        segment.save(update_fields=["text"])
        segment.refresh_from_db()
        self.assertEqual(segment.search_text, "gideon בגת")


class ImportTests(TestCase):
    def test_imports_by_audio_address_as_a_hidden_machine_draft(self) -> None:
        recording = shofetim_6()
        report = import_transcripts([("fixture", load())])
        self.assertEqual(len(report.created), 1, report.skipped)
        transcript = Transcript.objects.get(recording=recording)
        self.assertEqual(transcript.status, TranscriptStatus.MACHINE)
        self.assertEqual(transcript.pipeline, "ivrit")
        self.assertEqual(transcript.duration_ms, 95_500)
        self.assertEqual(transcript.language_mix, "en+he")
        lines = list(transcript.segments.all())
        # The blank line is dropped and the rest renumbered
        self.assertEqual([s.index for s in lines], [0, 1, 2, 3])
        self.assertEqual((lines[1].start_ms, lines[1].end_ms), (6200, 12040))
        self.assertEqual(lines[1].verse_ref, "6:11")
        self.assertEqual(lines[1].language, "he")
        self.assertEqual(lines[2].language, "mixed")
        self.assertEqual(lines[0].search_text[:17], "shofetim perek va")

    def test_falls_back_to_book_perek_and_teacher(self) -> None:
        recording = shofetim_6(audio="archives/elsewhere/s6.mp3")
        make_recording(section="shofetim", unit="6", series="second")
        report = import_transcripts([("fixture", load())])
        self.assertEqual(len(report.created), 1, report.skipped)
        self.assertTrue(Transcript.objects.filter(recording=recording).exists())

    def test_skips_what_it_cannot_place(self) -> None:
        report = import_transcripts([("fixture", load()), ("junk", {"x": 1})])
        self.assertEqual(len(report.skipped), 2)
        self.assertIn("no recording", report.skipped[0][1])
        self.assertIn("not a transcript", report.skipped[1][1])

    def test_again_replaces_a_draft_but_never_a_reviewed_one(self) -> None:
        recording = shofetim_6()
        import_transcripts([("fixture", load())])
        report = import_transcripts([("fixture", load())])
        self.assertEqual(len(report.updated), 1)
        self.assertEqual(TranscriptSegment.objects.count(), 4)
        Transcript.objects.filter(recording=recording).update(
            status=TranscriptStatus.IN_REVIEW
        )
        TranscriptSegment.objects.filter(index=0).update(text="Edited by a person")
        report = import_transcripts([("fixture", load())])
        self.assertIn("already in_review", report.skipped[0][1])
        self.assertTrue(
            TranscriptSegment.objects.filter(text="Edited by a person").exists()
        )

    def test_dry_run_writes_nothing(self) -> None:
        shofetim_6()
        report = import_transcripts([("fixture", load())], dry_run=True)
        self.assertEqual(len(report.created), 1)
        self.assertFalse(Transcript.objects.exists())

    def test_reads_folders_and_json_lines(self) -> None:
        import gzip
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            bundle = Path(folder) / "pilot.jsonl.gz"
            with gzip.open(bundle, "wt", encoding="utf-8") as handle:
                handle.write(json.dumps(load()) + "\n\n" + json.dumps(load()) + "\n")
            (Path(folder) / "notes.txt").write_text("not read")
            found = list(read_files([Path(folder), FIXTURE]))
        self.assertEqual(len(found), 3)

    def test_the_command(self) -> None:
        shofetim_6()
        out, err = io.StringIO(), io.StringIO()
        call_command("import_transcripts", str(FIXTURE), stdout=out, stderr=err)
        self.assertIn("1 created", out.getvalue())
        self.assertEqual(Transcript.objects.count(), 1)


class SearchTests(TestCase):
    def setUp(self) -> None:
        self.recording = shofetim_6()
        import_transcripts([("fixture", load())])

    def publish(self) -> None:
        Transcript.objects.update(status=TranscriptStatus.PUBLISHED)

    def test_machine_drafts_are_not_searched(self) -> None:
        self.assertEqual(search_transcripts("winepress"), [])
        hits = search_transcripts("winepress", include_drafts=True)
        self.assertEqual(len(hits), 1)
        self.assertFalse(hits[0].reviewed)

    def test_finds_the_moment_in_english_and_hebrew(self) -> None:
        self.publish()
        [hit] = search_transcripts("Gideon winepress")
        self.assertEqual(hit.recording_id, self.recording.id)
        self.assertEqual(hit.moments[0].start_ms, 980)
        self.assertTrue(hit.reviewed)
        # Pointing in the query is ignored; a prefix letter still matches
        [hit] = search_transcripts("גַּת")
        self.assertEqual(hit.moments[0].start_ms, 6200)
        self.assertEqual(hit.moments[0].verse_ref, "6:11")

    def test_every_word_must_be_in_the_line(self) -> None:
        self.publish()
        self.assertEqual(search_transcripts("Gideon fleece"), [])
        self.assertEqual(search_transcripts(""), [])

    def test_a_name_matches_its_other_spellings(self) -> None:
        self.publish()
        # "Gidon" is in the alias list with גדעון
        self.assertEqual(len(search_transcripts("Gidon")), 1)
