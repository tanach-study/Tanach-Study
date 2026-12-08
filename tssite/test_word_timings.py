"""Word timings of the טעמים readings and the word-by-word follow-along (spec
50; Track B 06)."""

import io
import json
import tempfile
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from tssite.library.api import texts
from tssite.media.api import TeamimReading
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording
from tssite.transcripts.api import (
    StubAligner,
    Timing,
    TimingsError,
    TimingsFile,
    WordTiming,
    checked_timings,
    reading_verses,
    timings_from_file,
    verse_words,
    write_timings,
)


def nach_reading() -> TeamimReading:
    recording = make_recording(
        section="shofetim", section_title="Shofetim", unit="6", audio="a/s6.mp3"
    )
    reader = Teacher.objects.create(
        title="Rabbi", fname="David", lname="Reader", tradition="sephardic"
    )
    return TeamimReading.objects.create(
        recording=recording, reader=reader, audio="teamim/shofetim-6.mp3"
    )


def torah_reading(part: int = 2) -> TeamimReading:
    recording = make_recording(
        division="torah",
        section="bereshit",
        section_title="Bereshit",
        unit="vayeshev",
        part=str(part),
        audio=f"/vayeshev{part}.mp3",
    )
    row = recording.part
    row.start_chapter, row.start_verse, row.end_chapter, row.end_verse = (
        "37",
        "23",
        "37",
        "36",
    )
    row.save()
    return TeamimReading.objects.create(recording=recording, audio="t/v2.mp3")


class TextTests(TestCase):
    def test_a_nach_reading_is_its_perek(self) -> None:
        verses = reading_verses(nach_reading())
        perek = texts.load_teamim_file("neviim_rishonim")["shofetim"].hebrew[5]
        self.assertEqual(len(verses), len(perek))
        self.assertEqual((verses[0].chapter, verses[0].verse), (6, 1))
        self.assertEqual(list(verses[10].words), verse_words(perek[10]))

    def test_a_torah_part_is_its_range(self) -> None:
        verses = reading_verses(torah_reading())
        self.assertEqual((verses[0].chapter, verses[0].verse), (37, 23))
        self.assertEqual((verses[-1].chapter, verses[-1].verse), (37, 36))

    def test_the_stub_spreads_every_word(self) -> None:
        reading = nach_reading()
        verses = reading_verses(reading)
        timings = StubAligner(100).align(reading, verses)
        self.assertEqual(len(timings), sum(len(v.words) for v in verses))
        self.assertEqual((timings[1].start_ms, timings[1].end_ms), (100, 200))


class WriteTests(TestCase):
    def setUp(self) -> None:
        self.reading = nach_reading()
        self.verses = reading_verses(self.reading)

    def test_file_rows_are_checked_against_the_text(self) -> None:
        count = len(self.verses[0].words)
        good = TimingsFile(
            reading=self.reading.pk,
            aligner="mfa-he",
            words=[(6, 1, 0, 0, 400, 0.9), (6, 1, count - 1, 400, 900, None)],
        )
        self.assertEqual(len(timings_from_file(good, self.verses)), 2)
        cases: list[tuple[list[tuple[int, int, int, int, int, float | None]], str]] = [
            ([(6, 1, count, 0, 9, None)], "not a word"),
            ([(9, 1, 0, 0, 9, None)], "not in this reading"),
            ([(6, 1, 0, 9, 9, None)], "ends before"),
        ]
        for words, message in cases:
            bad = TimingsFile(reading=self.reading.pk, aligner="x", words=words)
            with self.subTest(message), self.assertRaisesMessage(TimingsError, message):
                timings_from_file(bad, self.verses)

    def test_checked_words_survive_a_new_run_and_stub_is_never_served(self) -> None:
        write_timings(
            self.reading, [Timing(6, 1, 0, 0, 400), Timing(6, 1, 1, 400, 800)], "mfa"
        )
        self.assertEqual(checked_timings(self.reading.pk), [])
        WordTiming.objects.filter(word_index=0).update(checked=True)
        written = write_timings(
            self.reading, [Timing(6, 1, 0, 50, 450), Timing(6, 1, 1, 450, 850)], "mfa"
        )
        self.assertEqual((written.created, written.kept_checked), (1, 1))
        served = checked_timings(self.reading.pk)
        self.assertEqual([(t.word_index, t.start_ms) for t in served], [(0, 0)])
        write_timings(
            self.reading, StubAligner().align(self.reading, self.verses), "stub"
        )
        WordTiming.objects.filter(aligner="stub").update(checked=True)
        self.assertEqual(len(checked_timings(self.reading.pk)), 1)

    def test_command_stub_and_json(self) -> None:
        out = io.StringIO()
        call_command(
            "align_teamim", "--sefer", "shofetim", "--aligner", "stub", stdout=out
        )
        self.assertIn("(stub, unchecked)", out.getvalue())
        self.assertFalse(WordTiming.objects.filter(checked=True).exists())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.json"
            path.write_text(
                json.dumps(
                    {
                        "reading": self.reading.pk,
                        "aligner": "mfa",
                        "words": [[6, 1, 0, 0, 500, 0.8]],
                    }
                )
            )
            call_command("align_teamim", "--from-json", str(path), stdout=out)
            self.assertIn("1 words imported (unchecked)", out.getvalue())
            self.assertEqual(WordTiming.objects.count(), 1)
            path.write_text(
                json.dumps(
                    {
                        "reading": self.reading.pk,
                        "aligner": "mfa",
                        "words": [[6, 1, 999, 0, 5, None]],
                    }
                )
            )
            with self.assertRaises(CommandError):
                call_command("align_teamim", "--from-json", str(path), stdout=out)
        with self.assertRaises(CommandError):
            call_command("align_teamim", "--sefer", "shofetim")


@override_settings(**CDN_STORAGE)
class PageTests(TestCase):
    def test_timings_json_checked_only_and_off_by_default(self) -> None:
        reading = nach_reading()
        url = reverse("teamim_timings", args=[reading.pk])
        write_timings(
            reading, [Timing(6, 1, 0, 0, 400), Timing(6, 1, 1, 400, 800)], "mfa"
        )
        self.assertEqual(self.client.get(url).status_code, 404)
        with self.settings(TEAMIM_WORD_FOLLOW_ENABLED=True):
            self.assertEqual(self.client.get(url).status_code, 404)
            WordTiming.objects.filter(word_index=1).update(checked=True)
            body = self.client.get(url).json()
        self.assertEqual(
            body, {"reading": reading.pk, "chapter": 6, "words": [[6, 1, 1, 400, 800]]}
        )

    def test_the_perek_rail_names_the_reading(self) -> None:
        reading = nach_reading()
        html = self.client.get("/tanach-study/perakim/shofetim/6/").content.decode()
        self.assertIn(f'data-teamim-reading="{reading.pk}"', html)
        self.assertNotIn("word-follow.js", html)
        with self.settings(TEAMIM_WORD_FOLLOW_ENABLED=True):
            html = self.client.get("/tanach-study/perakim/shofetim/6/").content.decode()
        self.assertIn("word-follow.js", html)

    @override_settings(TEAMIM_WORD_FOLLOW_ENABLED=True)
    def test_the_tikkun_listens_along_for_a_part(self) -> None:
        reading = torah_reading()
        page = "/parasha-study/perakim/bereshit/vayeshev/tikkun/"
        html = self.client.get(f"{page}?part=2").content.decode()
        self.assertIn(f'data-teamim-reading="{reading.pk}"', html)
        self.assertIn('data-chapter="37" data-verse="23"', html)
        self.assertNotIn("data-teamim-reading", self.client.get(page).content.decode())
        with self.settings(TEAMIM_WORD_FOLLOW_ENABLED=False):
            html = self.client.get(f"{page}?part=2").content.decode()
        self.assertNotIn("data-teamim-reading", html)
