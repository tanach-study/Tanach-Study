import datetime

from django.apps import apps
from django.test import TestCase

from tssite.legacy.backfill import backfill
from tssite.media.models import recording_audio_location, teamim_reading_audio_location
from tssite.models import (
    Book,
    BookGroup,
    Class,
    Corpus,
    Part,
    Recording,
    Series,
    Sponsor,
    TalmudSponsor,
    TalmudStudy,
    Teacher,
    Teamim,
    TeamimReading,
    Unit,
    get_class_audio_location,
    get_talmud_audio_location,
    get_teamim_audio_location,
)


def sponsor_text(node: Book | Corpus | BookGroup | Unit | Part) -> str | None:
    return node.sponsor.text if node.sponsor else None


def teacher(first: str, **extra: str) -> Teacher:
    return Teacher.objects.create(
        title="Mr.", fname=first, lname="Salem", short_bio="s", long_bio="l", **extra
    )


class BackfillTests(TestCase):
    def setUp(self) -> None:
        self.jesse = teacher("Jesse")
        self.eli = teacher("Eli")
        day = datetime.datetime(2025, 10, 2, tzinfo=datetime.UTC)
        # Neviim: a perek in two parts (a, b), one with a sponsor
        self.nach_a = Class.objects.create(
            division="neviim_rishonim",
            division_title="Neviim Rishonim",
            division_sequence=2,
            segment_sequence=0,
            section="yehoshua",
            section_title="Yehoshua",
            section_sequence=1,
            section_sponsor="In memory of Y",
            unit="22",
            unit_title="Twenty-two",
            unit_sequence=22,
            part="a",
            part_sequence=1,
            series="first",
            series_title="First",
            series_sequence=1,
            audio="archives/Neviim Rishonim/Yehoshua/yehoshua-22a.mp3",
            audio_url="https://cdn.tanachstudy.com/archives/Neviim Rishonim/Yehoshua/yehoshua-22a.mp3",
            teacher=self.jesse,
            date=day,
        )
        self.nach_b = Class.objects.create(
            division="neviim_rishonim",
            division_title="Neviim Rishonim",
            division_sequence=2,
            segment_sequence=0,
            section="yehoshua",
            section_title="Yehoshua",
            section_sequence=1,
            section_sponsor="In memory of Y",
            unit="22",
            unit_title="Twenty-two",
            unit_sequence=22,
            part="b",
            part_sequence=2,
            series="first",
            series_title="First",
            series_sequence=1,
            teacher=self.jesse,
        )
        # Mishna: seder / masechet / perek / mishna
        self.mishna = Class.objects.create(
            division="mishna",
            division_title="Mishna",
            division_sponsor="In memory of Z",
            division_sequence=6,
            segment="moed",
            segment_name="Seder",
            segment_title="Moed",
            segment_sequence=2,
            section="yoma",
            section_name="Masechet",
            section_title="Yoma",
            section_sequence=5,
            unit="3",
            unit_name="Perek",
            unit_sequence=3,
            part="12",
            part_name="Mishna",
            part_title="Disdain",
            part_sequence=12,
            series="first",
            audio="archives/mishna/moed/yoma/moed-yoma-3-12-mr-jesse-salem.mp3",
            teacher=self.jesse,
        )
        # Parasha Plus: no part; first and second series; one with no series
        self.plus_first = Class.objects.create(
            division="parasha",
            division_title="Torah",
            division_sequence=7,
            segment="midrash",
            segment_title="Midrash",
            segment_sequence=6,
            section="bemidbar",
            section_title="Bemidbar",
            section_sequence=4,
            unit="naso",
            unit_title="Naso",
            unit_sequence=3,
            series="first",
            series_title="First",
            series_sequence=1,
            audio="archives/parasha/midrash/midrash-bemidbar-naso-mr-jesse-salem.mp3",
            teacher=self.jesse,
        )
        self.plus_second = Class.objects.create(
            division="parasha",
            division_title="Torah",
            division_sequence=7,
            segment="midrash",
            segment_title="Midrash",
            segment_sequence=6,
            section="bemidbar",
            section_title="Bemidbar",
            section_sequence=4,
            unit="naso",
            unit_title="Naso",
            unit_sequence=3,
            series="second",
            series_title="Second",
            series_sequence=2,
            audio="archives/parasha/midrash/midrash-bemidbar-naso-second-mr-jesse-salem.mp3",
            teacher=self.jesse,
        )
        self.plus_none = Class.objects.create(
            division="parasha",
            division_title="Torah",
            division_sequence=7,
            segment="midrash",
            segment_title="Midrash",
            segment_sequence=6,
            section="bemidbar",
            section_title="Bemidbar",
            section_sequence=4,
            unit="shelah",
            unit_sequence=4,
            series_sequence=1,
            teacher=self.eli,
        )
        # Torah: a part with a verse range
        self.torah = Class.objects.create(
            division="torah",
            division_title="Torah",
            division_sequence=1,
            section="bereshit",
            section_title="Bereshit",
            section_sequence=1,
            unit="noah",
            unit_title="Noach",
            unit_sequence=2,
            part="1",
            part_sequence=1,
            start_chapter="6",
            start_verse="9",
            end_chapter="6",
            end_verse="22",
            series="first",
            audio="archives/Torah/Bereshit/noah-1.mp3",
            teacher=self.jesse,
        )
        self.teamim = Teamim.objects.create(
            reader=self.eli,
            post=self.nach_a,
            audio="archives/Neviim Rishonim/Yehoshua/recordings/mr-eli-salem-yehoshua-22a-teamim.mp3",
        )
        sponsor = TalmudSponsor.objects.create(line_one="For", line_two="Sara")
        self.talmud = TalmudStudy.objects.create(
            seder="zeraim",
            seder_sequence=1,
            masechet="berachot",
            masechet_sequence=1,
            masechet_sponsor=sponsor,
            daf=2,
            audio="archives/talmud/zeraim/berachot/zeraim-berachot-2-mr-jesse-salem.mp3",
            teacher=self.jesse,
            date=day,
        )
        TalmudStudy.objects.create(
            seder="zeraim",
            seder_sequence=1,
            masechet="berachot",
            masechet_sequence=1,
            masechet_sponsor=sponsor,
            daf=2,
            teacher=self.eli,
            date=day,
        )

    def test_the_tree_holds_each_level_once(self) -> None:
        report = backfill(apps)
        self.assertEqual(
            sorted(Corpus.objects.values_list("key", flat=True)),
            ["mishna", "neviim_rishonim", "parasha", "talmud", "torah"],
        )
        self.assertEqual(
            report.created["recording"], 9
        )  # 7 classes and 2 talmud studies
        self.assertEqual(Recording.objects.count(), 9)
        # one perek, two parts
        unit = Unit.objects.get(book__slug="yehoshua", slug="22")
        self.assertEqual(unit.title, "Twenty-two")
        self.assertEqual(unit.sequence, 22)
        self.assertEqual(
            list(unit.parts.order_by("sequence").values_list("slug", flat=True)),
            ["a", "b"],
        )
        # the book's sponsor is stored once and shared
        self.assertEqual(
            sponsor_text(Book.objects.get(slug="yehoshua")), "In memory of Y"
        )
        self.assertEqual(Sponsor.objects.filter(text="In memory of Y").count(), 1)

    def test_names_and_sequences_land_on_their_level(self) -> None:
        backfill(apps)
        group = BookGroup.objects.get(corpus_id="mishna", slug="moed")
        self.assertEqual(
            (group.name, group.title, group.sequence), ("Seder", "Moed", 2)
        )
        corpus = Corpus.objects.get(key="mishna")
        self.assertEqual(corpus.sponsor.text, "In memory of Z")  # type: ignore[union-attr]
        part = Part.objects.get(unit__book__slug="yoma", slug="12")
        self.assertEqual(
            (part.name, part.title, part.sequence), ("Mishna", "Disdain", 12)
        )
        torah = Part.objects.get(unit__slug="noah", slug="1")
        self.assertEqual(
            (
                torah.start_chapter,
                torah.start_verse,
                torah.end_chapter,
                torah.end_verse,
            ),
            ("6", "9", "6", "22"),
        )

    def test_no_part_and_no_series_are_the_empty_slug(self) -> None:
        backfill(apps)
        whole = Part.objects.get(unit__slug="naso", unit__book__slug="bemidbar")
        self.assertEqual(whole.slug, "")
        plain = Recording.objects.get(legacy_key=f"class:{self.plus_none.pk}")
        self.assertEqual(plain.series.slug, "")
        self.assertEqual(plain.series.sequence, 1)
        self.assertEqual(
            sorted(
                Series.objects.filter(corpus_id="parasha").values_list(
                    "slug", flat=True
                )
            ),
            ["", "first", "second"],
        )

    def test_recordings_keep_their_audio_teacher_and_date(self) -> None:
        backfill(apps)
        recording = Recording.objects.get(legacy_key=f"class:{self.nach_a.pk}")
        self.assertEqual(recording.audio.name, self.nach_a.audio.name)
        self.assertEqual(recording.audio_url, self.nach_a.audio_url)
        self.assertEqual(recording.teacher, self.jesse)
        self.assertEqual(recording.date, self.nach_a.date)
        silent = Recording.objects.get(legacy_key=f"class:{self.nach_b.pk}")
        self.assertFalse(silent.audio)

    def test_teamim_follow_their_recording(self) -> None:
        backfill(apps)
        reading = TeamimReading.objects.get()
        self.assertEqual(reading.reader, self.eli)
        self.assertEqual(reading.recording.legacy_key, f"class:{self.nach_a.pk}")
        self.assertEqual(reading.audio.name, self.teamim.audio.name)

    def test_talmud_becomes_a_corpus_with_a_recording_per_study(self) -> None:
        backfill(apps)
        daf = Unit.objects.get(book__group__corpus_id="talmud", slug="2")
        self.assertEqual(daf.name, "Daf")
        self.assertEqual(daf.book.title, "Berachot")
        self.assertEqual(daf.book.group.title, "Zeraim")
        self.assertEqual(Recording.objects.filter(part__unit=daf).count(), 2)
        # the sponsor reads as str(TalmudSponsor) did: each line behind a space
        self.assertEqual(daf.book.sponsor.text, " For Sara")  # type: ignore[union-attr]

    def test_recordings_are_numbered_in_the_legacy_order(self) -> None:
        backfill(apps)
        keys = list(
            Recording.objects.order_by("id").values_list("legacy_key", flat=True)
        )
        expected = [
            f"class:{pk}"
            for pk in Class.objects.order_by("id").values_list("pk", flat=True)
        ]
        expected += [
            f"talmud:{pk}"
            for pk in TalmudStudy.objects.order_by("id").values_list("pk", flat=True)
        ]
        self.assertEqual(keys, expected)

    def test_running_it_again_changes_nothing(self) -> None:
        backfill(apps)
        report = backfill(apps)
        self.assertEqual(sum(report.created.values()), 0)
        self.assertEqual(sum(report.updated.values()), 0)
        self.assertEqual(sum(report.deleted.values()), 0)

    def test_edits_and_deletions_in_the_legacy_rows_carry_over(self) -> None:
        backfill(apps)
        Class.objects.filter(pk=self.nach_a.pk).update(unit_title="Renamed")
        self.nach_b.delete()
        TalmudStudy.objects.filter(pk=self.talmud.pk).update(teacher=self.eli)
        report = backfill(apps)
        self.assertEqual(
            Unit.objects.get(book__slug="yehoshua", slug="22").title, "Renamed"
        )
        self.assertEqual(report.deleted["recording"], 1)
        self.assertFalse(
            Recording.objects.filter(legacy_key=f"class:{self.nach_b.pk}").exists()
        )
        self.assertEqual(
            Recording.objects.get(legacy_key=f"talmud:{self.talmud.pk}").teacher,
            self.eli,
        )

    def test_recordings_made_in_the_new_models_are_left_alone(self) -> None:
        backfill(apps)
        part = Part.objects.get(unit__slug="noah")
        series = Series.objects.get(corpus_id="torah", slug="first")
        native = Recording.objects.create(part=part, series=series, teacher=self.eli)
        backfill(apps)
        self.assertTrue(Recording.objects.filter(pk=native.pk).exists())

    def test_rows_that_disagree_keep_the_first_in_page_order_and_are_reported(
        self,
    ) -> None:
        Class.objects.filter(pk=self.nach_b.pk).update(
            unit_title="Other title", section_sponsor="Someone else"
        )
        report = backfill(apps)
        # part a sorts first (part_sequence 1), so its values win
        self.assertEqual(
            Unit.objects.get(book__slug="yehoshua", slug="22").title, "Twenty-two"
        )
        self.assertEqual(
            sponsor_text(Book.objects.get(slug="yehoshua")), "In memory of Y"
        )
        real = {(c.level, c.key) for c in report.conflicts if not c.cosmetic}
        self.assertIn(("unit", ("neviim_rishonim", "", "yehoshua", "22")), real)
        self.assertIn(("book", ("neviim_rishonim", "", "yehoshua")), real)

    def test_empty_against_missing_is_cosmetic(self) -> None:
        Class.objects.filter(pk=self.nach_b.pk).update(unit_title="")
        Class.objects.filter(pk=self.nach_a.pk).update(unit_title=None)
        report = backfill(apps)
        conflicts = [c for c in report.conflicts if c.level == "unit"]
        self.assertTrue(conflicts)
        self.assertTrue(all(c.cosmetic for c in conflicts))

    def test_upload_paths_match_the_legacy_models(self) -> None:
        backfill(apps)
        for row in Class.objects.exclude(teacher=None):
            recording = Recording.objects.get(legacy_key=f"class:{row.pk}")
            with self.subTest(row=str(row)):
                self.assertEqual(
                    recording_audio_location(recording, "x.mp3"),
                    get_class_audio_location(row, "x.mp3"),
                )
        for study in TalmudStudy.objects.all():
            recording = Recording.objects.get(legacy_key=f"talmud:{study.pk}")
            self.assertEqual(
                recording_audio_location(recording, "x.mp3"),
                get_talmud_audio_location(study, "x.mp3"),
            )
        reading = TeamimReading.objects.get()
        self.assertEqual(
            teamim_reading_audio_location(reading, "x.mp3"),
            get_teamim_audio_location(self.teamim, "x.mp3"),
        )
