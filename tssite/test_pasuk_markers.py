"""Pasuk markers, chapters, note sheets and the podcast feed tags (spec 49;
Track B 05)."""

import datetime
import io

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from tssite.media.api import Recording
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording
from tssite.transcripts import review
from tssite.transcripts.api import (
    ChapterEdit,
    DraftStatus,
    MarkerStatus,
    OutlineDrafter,
    PasukMarker,
    RecordingChapter,
    ShiurNote,
    Source,
    Transcript,
    TranscriptSegment,
    TranscriptStatus,
    add_marker,
    chapter_title,
    chapters_document,
    confirmed_markers,
    draft_note,
    feed_extras,
    hebrew_number,
    replace_chapters,
    save_note,
    set_chapters_status,
    set_note_status,
    store_suggestions,
    suggest,
)
from tssite.transcripts.text import parse_clock

LINES = [
    (0, 5000, "Welcome back to Shofetim perek 6", ""),
    (5000, 9000, "פסוק א', ויעשו בני ישראל הרע", ""),
    (9000, 14000, "ויעשו בני ישראל הרע בעיני ה׳", "6:1"),
    (70000, 75000, "Now look at pasuk 11, the angel", ""),
    (75000, 80000, "ויבא מלאך ה׳ וישב תחת האלה", "6:11-12"),
    (90000, 95000, "ולכן, בפסוק כג, שלום לך", ""),
    (99000, 104000, "Rashi on perek 7 verse 2 says", ""),
]


def class_recording(**extra: object) -> Recording:
    teacher = Teacher.objects.create(title="Rabbi", fname="Joey", lname="Mizrachi")
    return make_recording(
        section="shofetim",
        section_title="Shofetim",
        unit="6",
        teacher=teacher,
        audio="archives/shofetim-6.mp3",
        date=datetime.datetime(2026, 1, 5, tzinfo=datetime.UTC),
        **extra,  # type: ignore[arg-type]
    )


def transcript_for(
    recording: Recording, status: str = TranscriptStatus.PUBLISHED
) -> Transcript:
    transcript = Transcript.objects.create(recording=recording, status=status)
    for i, (start, end, text, ref) in enumerate(LINES):
        TranscriptSegment.objects.create(
            transcript=transcript,
            index=i,
            start_ms=start,
            end_ms=end,
            text=text,
            verse_ref=ref,
        )
    return transcript


class NumberTests(TestCase):
    def test_hebrew_numerals_and_clocks(self) -> None:
        self.assertEqual(hebrew_number("יא"), 11)
        self.assertEqual(hebrew_number("ט״ו"), 15)
        self.assertEqual(hebrew_number("טז"), 16)
        self.assertEqual(hebrew_number("כג'"), 23)
        self.assertIsNone(hebrew_number("שלום"))
        self.assertEqual(parse_clock("12:05"), 725_000)
        self.assertEqual(parse_clock("1:02:03"), 3_723_000)
        self.assertEqual(parse_clock("75.5"), 75_500)
        self.assertIsNone(parse_clock("abc"))
        self.assertIsNone(parse_clock("1:-2"))


class MarkerTests(TestCase):
    def setUp(self) -> None:
        self.recording = class_recording()
        self.transcript = transcript_for(self.recording)
        self.staff = User.objects.create_user("staff", is_staff=True)

    def test_suggestions_from_quotes_and_names(self) -> None:
        found = suggest(list(self.transcript.segments.order_by("index")), 6)
        self.assertEqual(
            [(s.chapter, s.verse, s.start_ms) for s in found],
            [(6, 1, 5000), (6, 11, 70000), (6, 23, 90000), (7, 2, 99000)],
        )
        self.assertEqual(found[0].why, "names it")

    def test_store_keeps_people_s_markers(self) -> None:
        add_marker(self.recording, 6, 11, 71000, self.staff, confirmed=True)
        self.assertEqual(store_suggestions(self.transcript), 3)
        self.assertEqual(store_suggestions(self.transcript), 3)  # replaces, no pile-up
        self.assertEqual(
            PasukMarker.objects.filter(recording=self.recording).count(), 4
        )
        shown = confirmed_markers(self.recording.pk)
        self.assertEqual([(m.chapter, m.verse) for m in shown], [(6, 11)])
        self.assertEqual(shown[0].source, Source.MANUAL)

    def test_command(self) -> None:
        out = io.StringIO()
        call_command("suggest_markers", "--sefer", "shofetim", stdout=out)
        self.assertIn("4 pasuk markers suggested", out.getvalue())
        self.assertFalse(
            PasukMarker.objects.filter(status=MarkerStatus.CONFIRMED).exists()
        )


class SheetTests(TestCase):
    def setUp(self) -> None:
        self.recording = class_recording()
        self.transcript = transcript_for(self.recording)
        self.rav = User.objects.create_user("rav", is_staff=True)

    def chapters(self) -> None:
        replace_chapters(
            self.recording,
            [
                ChapterEdit(440_000, "The winepress", "הגת"),
                ChapterEdit(0, "The angel", ""),
                ChapterEdit(9, "  ", ""),
            ],
        )

    def test_chapters_are_drafts_in_time_order(self) -> None:
        self.chapters()
        rows = list(RecordingChapter.objects.order_by("start_ms"))
        self.assertEqual([r.title_en for r in rows], ["The angel", "The winepress"])
        self.assertTrue(all(r.status == DraftStatus.DRAFT for r in rows))
        self.assertEqual(chapter_title(rows[1]), "The winepress (הגת)")
        document = chapters_document(rows)
        self.assertEqual(document["version"], "1.2.0")
        self.assertEqual(
            document["chapters"],
            [
                {"startTime": 0.0, "title": "The angel"},
                {"startTime": 440.0, "title": "The winepress (הגת)"},
            ],
        )

    def test_outline_note_and_its_rules(self) -> None:
        self.chapters()
        add_marker(self.recording, 6, 1, 5000, self.rav, confirmed=True)
        add_marker(self.recording, 6, 24, 9000, self.rav, confirmed=True)
        note = draft_note(self.transcript, OutlineDrafter())
        assert note is not None
        self.assertEqual(
            note.body.splitlines(),
            ["Shofetim 6", "Pesukim: 6:1–6:24", "The angel", "The winepress (הגת)"],
        )
        self.assertEqual((note.drafted_by, note.status), ("outline", "draft"))
        self.assertIsNone(draft_note(self.transcript, OutlineDrafter()))
        self.assertTrue(
            set_note_status(self.recording, DraftStatus.PUBLISHED, self.rav)
        )
        self.assertIsNone(draft_note(self.transcript, OutlineDrafter(), replace=True))
        saved = save_note(self.recording, " One  \n\n Two ")
        self.assertEqual((saved.body, saved.status), ("One\nTwo", "draft"))

    def test_an_empty_note_cannot_be_published(self) -> None:
        save_note(self.recording, "  ")
        self.assertFalse(set_note_status(self.recording, DraftStatus.PUBLISHED, None))

    def test_feed_extras_are_published_only(self) -> None:
        self.chapters()
        save_note(self.recording, "One")
        other = transcript_for(
            make_recording(section="shofetim", unit="7"), TranscriptStatus.MACHINE
        )
        ids = [self.recording.pk, other.recording_id]
        self.assertEqual(
            {
                k: (v.transcript, v.chapters, v.note)
                for k, v in feed_extras(ids).items()
            },
            {self.recording.pk: (True, False, "")},
        )
        set_chapters_status(self.recording, DraftStatus.PUBLISHED)
        set_note_status(self.recording, DraftStatus.PUBLISHED, self.rav)
        extras = feed_extras(ids)[self.recording.pk]
        self.assertEqual((extras.chapters, extras.note), (True, "One"))

    def test_draft_notes_command(self) -> None:
        out = io.StringIO()
        call_command("draft_notes", "--recording", str(self.recording.pk), stdout=out)
        self.assertIn("1 notes drafted (outline)", out.getvalue())
        self.assertEqual(ShiurNote.objects.get().status, DraftStatus.DRAFT)


@override_settings(**CDN_STORAGE)
class PublicTests(TestCase):
    def setUp(self) -> None:
        self.recording = class_recording(audio_bytes=1234)
        self.transcript = transcript_for(self.recording)
        self.rav = User.objects.create_user("rav", is_staff=True)

    def test_markers_json_confirmed_only_and_off_by_default(self) -> None:
        url = reverse("transcript_markers", args=[self.recording.pk])
        add_marker(self.recording, 6, 1, 5000, self.rav, confirmed=False)
        self.assertEqual(self.client.get(url).status_code, 404)
        with self.settings(PASUK_FOLLOW_ENABLED=True):
            self.assertEqual(self.client.get(url).status_code, 404)
            add_marker(self.recording, 6, 11, 70000, self.rav, confirmed=True)
            body = self.client.get(url).json()
        self.assertEqual(
            body,
            {"recording": self.recording.pk, "chapter": 6, "markers": [[70000, 6, 11]]},
        )

    def test_chapters_json_published_only(self) -> None:
        url = reverse("transcript_chapters", args=[self.recording.pk])
        replace_chapters(self.recording, [ChapterEdit(0, "The angel", "המלאך")])
        with self.settings(PODCAST_CHAPTERS_ENABLED=True):
            self.assertEqual(self.client.get(url).status_code, 404)
            set_chapters_status(self.recording, DraftStatus.PUBLISHED)
            response = self.client.get(url)
        self.assertEqual(response["Content-Type"], "application/json+chapters")
        self.assertEqual(response.json()["chapters"][0]["title"], "The angel (המלאך)")
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_the_page_loads_the_script_only_with_the_flag(self) -> None:
        page = "/tanach-study/perakim/shofetim/6/"
        self.assertNotContains(self.client.get(page), "pasuk-follow.js")
        with self.settings(PASUK_FOLLOW_ENABLED=True):
            response = self.client.get(page)
        self.assertContains(response, "pasuk-follow.js")
        self.assertContains(response, 'data-t-follow="Follow the pasuk"')

    def feed(self, path: str = "/feeds/podcast/tanach-study") -> bytes:
        return self.client.get(path).content

    def test_feeds_are_unchanged_without_published_extras(self) -> None:
        self.transcript.status = TranscriptStatus.MACHINE
        self.transcript.save()
        replace_chapters(self.recording, [ChapterEdit(0, "The angel")])
        save_note(self.recording, "A draft note")
        before = self.feed()
        with self.settings(
            PODCAST_CHAPTERS_ENABLED=True, TRANSCRIPT_PLAYER_ENABLED=True
        ):
            after = self.feed()
        self.assertEqual(before, after)
        self.assertNotIn(b"podcastindex", after)
        self.assertNotIn(b"A draft note", after)

    @override_settings(PODCAST_CHAPTERS_ENABLED=True, TRANSCRIPT_PLAYER_ENABLED=True)
    def test_feeds_carry_published_transcripts_chapters_and_notes(self) -> None:
        replace_chapters(self.recording, [ChapterEdit(0, "The angel")])
        set_chapters_status(self.recording, DraftStatus.PUBLISHED)
        save_note(self.recording, "Gideon <threshes>\nThe angel")
        set_note_status(self.recording, DraftStatus.PUBLISHED, self.rav)
        xml = self.feed().decode()
        rid = self.recording.pk
        self.assertIn('xmlns:podcast="https://podcastindex.org/namespace/1.0"', xml)
        self.assertIn(
            '<podcast:transcript language="en" type="text/vtt" '
            f'url="https://www.tanachstudy.com/transcripts/{rid}.vtt"/>',
            xml,
        )
        self.assertIn(
            '<podcast:chapters type="application/json+chapters" '
            f'url="https://www.tanachstudy.com/transcripts/{rid}/chapters.json"/>',
            xml,
        )
        self.assertIn("Gideon &amp;lt;threshes&amp;gt;", xml)

    @override_settings(PODCAST_CHAPTERS_ENABLED=True, TRANSCRIPT_PLAYER_ENABLED=False)
    def test_no_transcript_tag_without_the_captions_route(self) -> None:
        xml = self.feed().decode()
        self.assertNotIn("podcast:transcript", xml)
        self.assertNotIn("xmlns:podcast", xml)


@override_settings(TRANSCRIPT_REVIEW_ENABLED=True, **CDN_STORAGE)
class ReviewScreenTests(TestCase):
    def setUp(self) -> None:
        self.recording = class_recording()
        self.transcript = transcript_for(self.recording, TranscriptStatus.IN_REVIEW)
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.rav = User.objects.create_user("rav", is_staff=True)
        self.rav.groups.add(review.ensure_reviewers_group())

    def post(self, name: str, **data: object) -> None:
        url = reverse(f"admin:transcript_review_{name}", args=[self.recording.pk])
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, response.content[:300])

    def test_staff_suggest_and_mark_but_cannot_confirm(self) -> None:
        self.client.force_login(self.staff)
        self.post("markers", action="suggest")
        self.post("markers", action="add", chapter="6", verse="14", start="9:22")
        self.post("markers", action="confirm-all")
        self.assertFalse(
            PasukMarker.objects.filter(status=MarkerStatus.CONFIRMED).exists()
        )
        manual = PasukMarker.objects.get(verse=14)
        self.assertEqual((manual.start_ms, manual.source), (562_000, "manual"))
        screen = self.client.get(
            reverse("admin:transcript_review", args=[self.recording.pk])
        )
        self.assertContains(screen, "Mark pasuk here")
        self.assertContains(screen, "5 to confirm")
        self.assertNotContains(screen, ">Confirm all<")

    def test_a_reviewer_confirms_and_publishes(self) -> None:
        self.client.force_login(self.rav)
        self.post("markers", action="suggest")
        first = PasukMarker.objects.order_by("start_ms").first()
        assert first is not None
        self.post("markers", action="confirm", marker=str(first.pk))
        self.assertEqual([m.verse for m in confirmed_markers(self.recording.pk)], [1])
        self.post("markers", action="add", chapter="6", verse="3", start="0:30")
        self.assertEqual(len(confirmed_markers(self.recording.pk)), 2)
        self.post(
            "chapters",
            action="save",
            start=["0:00", "7:20", ""],
            title_en=["The angel", "The winepress", ""],
            title_he=["", "הגת", ""],
        )
        self.post("chapters", action="publish")
        self.assertEqual(
            RecordingChapter.objects.filter(status=DraftStatus.PUBLISHED).count(), 2
        )
        self.post("note", action="draft")
        self.post("note", action="publish")
        note = ShiurNote.objects.get()
        self.assertEqual((note.status, note.reviewed_by), ("published", self.rav))
        self.assertIn("The winepress (הגת)", note.body)

    def test_bad_chapter_time_saves_nothing(self) -> None:
        self.client.force_login(self.staff)
        self.post(
            "chapters", action="save", start=["soon"], title_en=["X"], title_he=[""]
        )
        self.assertFalse(RecordingChapter.objects.exists())
        self.post("chapters", action="publish")  # refused for staff
        self.post("note", action="save", body="One\nTwo")
        self.post("note", action="publish")
        self.assertEqual(ShiurNote.objects.get().status, "draft")
