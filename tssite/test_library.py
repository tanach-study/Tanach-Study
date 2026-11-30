from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from tssite.core.audio_paths import (
    AudioKey,
    class_audio_path,
    talmud_audio_path,
    teamim_audio_path,
)
from tssite.media.models import recording_audio_location, teamim_reading_audio_location
from tssite.models import Book, BookGroup, Corpus, Part, Series, Teacher, TeamimReading
from tssite.testing import make_recording


def key(**extra: str | None) -> AudioKey:
    base: dict[str, str | None] = {
        "division": "torah",
        "segment": None,
        "section": "bereshit",
        "section_title": "Bereshit",
        "unit": "noah",
        "part": "1",
        "series": "first",
        "teacher_string": "mr-jesse-salem",
    }
    base.update(extra)
    return AudioKey(**base)  # type: ignore[arg-type]  # the dict is built from AudioKey's own fields


class AudioPathTests(SimpleTestCase):
    """The paths the recordings already uploaded live at, one per corpus."""

    def test_torah(self) -> None:
        self.assertEqual(class_audio_path(key()), "archives/Torah/Bereshit/noah-1.mp3")

    def test_nach_with_and_without_a_part(self) -> None:
        nach = key(division="neviim_rishonim", section="yehoshua", unit="22", part=None)
        self.assertEqual(
            class_audio_path(nach), "archives/Neviim Rishonim/Yehoshua/yehoshua-22.mp3"
        )
        self.assertEqual(
            class_audio_path(key(**{**nach.__dict__, "part": "a"})),
            "archives/Neviim Rishonim/Yehoshua/yehoshua-22a.mp3",
        )

    def test_ketuvim_uses_the_title_for_the_folder(self) -> None:
        ketuvim = key(
            division="ketuvim",
            section="tehillim",
            section_title="Tehillim",
            unit="3",
            part=None,
        )
        self.assertEqual(
            class_audio_path(ketuvim), "archives/Ketuvim/Tehillim/tehillim-3.mp3"
        )

    def test_parasha_plus_names_the_second_round(self) -> None:
        plus = key(
            division="parasha", segment="midrash", section="bemidbar", unit="naso"
        )
        self.assertEqual(
            class_audio_path(plus),
            "archives/parasha/midrash/midrash-bemidbar-naso-mr-jesse-salem.mp3",
        )
        self.assertEqual(
            class_audio_path(key(**{**plus.__dict__, "series": "second"})),
            "archives/parasha/midrash/midrash-bemidbar-naso-second-mr-jesse-salem.mp3",
        )

    def test_mishna(self) -> None:
        mishna = key(
            division="mishna", segment="moed", section="yoma", unit="3", part="12"
        )
        self.assertEqual(
            class_audio_path(mishna),
            "archives/mishna/moed/yoma/moed-yoma-3-12-mr-jesse-salem.mp3",
        )

    def test_teamim_and_talmud(self) -> None:
        self.assertEqual(
            teamim_audio_path(key(), "mr-eli-salem"),
            "archives/Torah/Bereshit/recordings/mr-eli-salem-noah-1-teamim.mp3",
        )
        self.assertEqual(
            talmud_audio_path("zeraim", "berachot", 2, "mr-jesse-salem"),
            "archives/talmud/zeraim/berachot/zeraim-berachot-2-mr-jesse-salem.mp3",
        )

    def test_an_unknown_corpus_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            class_audio_path(key(division="nope"))


class RecordingPathTests(TestCase):
    def setUp(self) -> None:
        self.jesse = Teacher.objects.create(
            title="Mr.", fname="Jesse", lname="Salem", short_bio="s", long_bio="l"
        )
        self.eli = Teacher.objects.create(
            title="Mr.", fname="Eli", lname="Salem", short_bio="s", long_bio="l"
        )

    def test_a_recording_is_stored_where_its_place_in_the_library_says(self) -> None:
        recording = make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="noah",
            part="1",
            teacher=self.jesse,
        )
        self.assertEqual(
            recording_audio_location(recording, "x.mp3"),
            "archives/Torah/Bereshit/noah-1.mp3",
        )

    def test_the_empty_series_is_no_series(self) -> None:
        recording = make_recording(
            division="parasha",
            segment="midrash",
            section="bemidbar",
            unit="naso",
            series="",
            teacher=self.jesse,
        )
        self.assertEqual(
            recording_audio_location(recording, "x.mp3"),
            "archives/parasha/midrash/midrash-bemidbar-naso-mr-jesse-salem.mp3",
        )

    def test_a_talmud_recording(self) -> None:
        recording = make_recording(
            division="talmud",
            segment="zeraim",
            section="berachot",
            unit="2",
            series="",
            teacher=self.jesse,
        )
        self.assertEqual(
            recording_audio_location(recording, "x.mp3"),
            "archives/talmud/zeraim/berachot/zeraim-berachot-2-mr-jesse-salem.mp3",
        )

    def test_a_reading_goes_beside_its_recording(self) -> None:
        recording = make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="noah",
            part="1",
            teacher=self.jesse,
        )
        reading = TeamimReading.objects.create(recording=recording, reader=self.eli)
        self.assertEqual(
            teamim_reading_audio_location(reading, "x.mp3"),
            "archives/Torah/Bereshit/recordings/mr-eli-salem-noah-1-teamim.mp3",
        )

    def test_a_recording_needs_a_teacher_to_be_named(self) -> None:
        with self.assertRaises(ValueError):
            recording_audio_location(make_recording(), "x.mp3")


class LibraryKeysTests(TestCase):
    def test_each_level_is_unique_among_its_siblings(self) -> None:
        make_recording(unit="1")
        corpus = Corpus.objects.get(key="neviim_rishonim")
        group = BookGroup.objects.get(corpus=corpus, slug="")
        book = Book.objects.get(group=group, slug="yehoshua")
        for create in (
            lambda: BookGroup.objects.create(corpus=corpus, slug=""),
            lambda: Book.objects.create(group=group, slug="yehoshua"),
            lambda: Part.objects.create(unit=book.units.get(slug="1"), slug=""),
            lambda: Series.objects.create(corpus=corpus, slug="first"),
        ):
            with self.assertRaises(IntegrityError), transaction.atomic():
                create()
