"""Places from OpenBible.info (spec 44): the importer, the Hebrew verse numbers, the
map's geometry and the chart layout. A subset of the real data, no network."""

import json
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from tssite.images.api import (
    LIKELY,
    Place,
    PlaceMention,
    import_places,
    places_for_perek,
    to_hebrew,
)
from tssite.images.landmap import build_map
from tssite.images.places import OSIS_BOOKS, english_name_ok, short_comment
from tssite.library.family import (
    MAX_SVG_LEAVES,
    ChartFile,
    Person,
    family_chart,
    layout,
    validate_chart,
)
from tssite.testing import make_recording

DATA = Path(__file__).parent / "images" / "test_data" / "openbible_ancient_subset.jsonl"


def make_books() -> None:
    make_recording(division="neviim_rishonim", section="yehoshua", unit="15")
    make_recording(division="neviim_rishonim", section="shofetim", unit="6")
    make_recording(division="tere_assar", section="yoel", unit="4")
    make_recording(division="tere_assar", section="malachi", unit="3")
    make_recording(division="tere_assar", section="yonah", unit="2")
    make_recording(division="ketuvim", section="ruth", unit="1")


class VersificationTests(SimpleTestCase):
    def test_the_perakim_that_differ_are_moved_to_the_hebrew_numbers(self) -> None:
        self.assertEqual(to_hebrew("Joel", 2, 28), (3, 1))
        self.assertEqual(to_hebrew("Joel", 2, 27), (2, 27))
        self.assertEqual(to_hebrew("Joel", 3, 12), (4, 12))
        self.assertEqual(to_hebrew("Mal", 4, 2), (3, 20))
        self.assertEqual(to_hebrew("Jonah", 1, 17), (2, 1))
        self.assertEqual(to_hebrew("Jonah", 2, 10), (2, 11))
        self.assertEqual(to_hebrew("Hos", 1, 10), (2, 1))
        self.assertEqual(to_hebrew("Isa", 9, 6), (9, 5))
        self.assertEqual(to_hebrew("2Sam", 18, 33), (19, 1))
        self.assertEqual(to_hebrew("1Kgs", 4, 21), (5, 1))

    def test_other_verses_stay_where_they_are(self) -> None:
        self.assertEqual(to_hebrew("Josh", 15, 63), (15, 63))
        self.assertEqual(to_hebrew("Judg", 6, 11), (6, 11))

    def test_every_book_we_import_is_a_book_of_the_library(self) -> None:
        for osis in OSIS_BOOKS:
            with self.subTest(osis):
                self.assertTrue(english_name_ok(osis))


class LegendNameTests(SimpleTestCase):
    def test_a_long_note_is_cut_to_its_first_clause_and_markup_is_dropped(self) -> None:
        note = (
            "a possible settlement, from which the region might take its name; "
            '<source id="s3f220c">Anchor Yale Bible Dictionary</source>'
        )
        self.assertEqual(short_comment(note), "a possible settlement")
        self.assertEqual(short_comment("in Judah"), "in Judah")
        self.assertLessEqual(len(short_comment("word " * 30)), 41)


class ImportTests(TestCase):
    def setUp(self) -> None:
        make_books()

    def test_places_and_their_verses_are_imported_with_hebrew_numbers(self) -> None:
        report = import_places(DATA)
        self.assertGreater(report.places, 100)
        self.assertEqual(report.problems, [])
        ophrah = Place.objects.get(slug="ophrah-2")
        self.assertEqual(ophrah.confidence, 506)
        self.assertIsNotNone(ophrah.lat)
        self.assertTrue(
            ophrah.mentions.filter(book__slug="shofetim", chapter=6, verse=11).exists()
        )

    def test_the_torah_and_the_new_testament_are_skipped(self) -> None:
        line = {
            "id": "zz1",
            "friendly_id": "Testplace 1",
            "url_slug": "testplace-1",
            "identifications": [
                {"score": {"time_total": 900}, "resolutions": [{"lonlat": "35.0,32.0"}]}
            ],
            "verses": [
                {"osis": "Gen.12.6"},
                {"osis": "Matt.2.1"},
                {"osis": "Josh.15.44"},
            ],
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.jsonl"
            path.write_text(json.dumps(line) + "\n", "utf-8")
            report = import_places(path)
        self.assertEqual(report.skipped_not_tanach, 2)
        self.assertEqual(report.mentions, 1)
        self.assertFalse(PlaceMention.objects.filter(book__slug="bereshit").exists())

    def test_joel_2_28_is_stored_as_joel_3_1(self) -> None:
        line = {
            "id": "zz2",
            "friendly_id": "Joelplace 1",
            "url_slug": "joelplace-1",
            "identifications": [
                {"score": {"time_total": 900}, "resolutions": [{"lonlat": "35.0,32.0"}]}
            ],
            "verses": [{"osis": "Joel.2.28"}],
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.jsonl"
            path.write_text(json.dumps(line) + "\n", "utf-8")
            import_places(path)
        self.assertTrue(
            PlaceMention.objects.filter(book__slug="yoel", chapter=3, verse=1).exists()
        )
        self.assertFalse(
            PlaceMention.objects.filter(book__slug="yoel", chapter=2).exists()
        )

    def test_importing_again_changes_nothing(self) -> None:
        import_places(DATA)
        counts = (Place.objects.count(), PlaceMention.objects.count())
        import_places(DATA)
        self.assertEqual((Place.objects.count(), PlaceMention.objects.count()), counts)

    def test_a_dry_run_writes_nothing(self) -> None:
        report = import_places(DATA, dry_run=True)
        self.assertGreater(report.places, 0)
        self.assertEqual(Place.objects.count(), 0)

    def test_a_bad_line_is_reported_and_the_rest_imported(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.jsonl"
            good = DATA.read_text("utf-8").splitlines()[0]
            path.write_text("not json\n" + good + "\n", "utf-8")
            report = import_places(path)
        self.assertEqual(len(report.problems), 1)

    def test_the_command(self) -> None:
        call_command("import_openbible_places", str(DATA), "--dry-run")
        self.assertEqual(Place.objects.count(), 0)


class PerekMapTests(TestCase):
    def setUp(self) -> None:
        make_books()
        import_places(DATA)

    def test_yehoshua_15_draws_the_places_that_are_likely_and_lists_the_rest(
        self,
    ) -> None:
        result = places_for_perek("yehoshua", 15)
        assert result is not None
        self.assertGreater(len(result.legend), 40)
        self.assertGreater(len(result.uncertain), 5)
        self.assertEqual(len(result.legend), len(result.geometry.dots))
        likely = Place.objects.filter(
            mentions__book__slug="yehoshua",
            mentions__chapter=15,
            confidence__gte=LIKELY,
            lat__isnull=False,
        ).distinct()
        self.assertEqual(len(result.legend), likely.count())
        self.assertEqual(
            [item.number for item in result.legend],
            list(range(1, len(result.legend) + 1)),
        )

    def test_places_come_in_the_order_of_their_first_pasuk(self) -> None:
        result = places_for_perek("yehoshua", 15)
        assert result is not None
        first_verses = [
            int(i.verses.split(":")[1].split(",")[0].split("\u2013")[0])
            for i in result.legend
        ]
        self.assertEqual(first_verses, sorted(first_verses))

    def test_a_perek_with_no_place_has_no_map(self) -> None:
        self.assertIsNone(places_for_perek("yehoshua", 14))
        self.assertIsNone(places_for_perek("nowhere", 1))

    def test_the_credit_is_always_there(self) -> None:
        result = places_for_perek("shofetim", 6)
        assert result is not None
        self.assertEqual(result.credit, "Place data: OpenBible.info, CC BY 4.0")

    def test_a_place_with_a_low_score_is_listed_as_uncertain(self) -> None:
        low = Place.objects.create(
            slug="low", name_en="Lowplace", lat=31.0, lon=35.0, confidence=100
        )
        mention = Place.objects.get(slug="ophrah-2").mentions.filter(chapter=6).first()
        assert mention is not None
        PlaceMention.objects.create(place=low, book=mention.book, chapter=6, verse=99)
        result = places_for_perek("shofetim", 6)
        assert result is not None
        self.assertIn("Lowplace", [u.name for u in result.uncertain])
        self.assertNotIn("Lowplace", [i.name for i in result.legend])


class GeometryTests(SimpleTestCase):
    def place(self, name: str, lon: float, lat: float) -> Place:
        return Place(slug=name, name_en=name, lon=lon, lat=lat, confidence=900)

    def test_the_land_fits_a_fixed_frame_and_dots_land_inside(self) -> None:
        geo = build_map(
            [self.place("Jerusalem", 35.23, 31.78), self.place("Dan", 35.65, 33.25)]
        )
        self.assertEqual((geo.width, geo.height), (round(2.2 * 0.848 * 100), 355))
        self.assertTrue(
            all(0 <= d.x <= geo.width and 0 <= d.y <= geo.height for d in geo.dots)
        )
        north, south = geo.dots[1], geo.dots[0]
        self.assertLess(north.y, south.y)
        self.assertEqual(
            [s.kind for s in geo.shapes], ["sea", "coast", "lake", "lake", "river"]
        )

    def test_far_places_make_the_frame_grow(self) -> None:
        near = build_map([self.place("Jerusalem", 35.23, 31.78)])
        far = build_map(
            [self.place("Jerusalem", 35.23, 31.78), self.place("Babylon", 44.4, 32.5)]
        )
        self.assertGreater(far.width, near.width)

    def test_places_without_a_position_are_not_drawn(self) -> None:
        nowhere = Place(slug="n", name_en="N", confidence=900)
        self.assertEqual(build_map([nowhere]).dots, [])

    def test_the_view_box_matches_the_size(self) -> None:
        geo = build_map([])
        self.assertEqual(geo.view_box, f"0 0 {geo.width} {geo.height}")


class FamilyChartTests(SimpleTestCase):
    def test_the_two_charts_that_ship_are_valid_and_laid_out(self) -> None:
        ruth = family_chart("ruth", "4")
        assert ruth is not None
        self.assertEqual(len(ruth.nodes), 10)
        self.assertEqual(len(ruth.edges), 9)
        self.assertFalse(ruth.as_outline)
        self.assertEqual(ruth.verses, "Ruth 4:18-22")
        sam = family_chart("shemuel2", "3")
        assert sam is not None
        self.assertEqual(sum(1 for n in sam.nodes if n.kind == "wife"), 6)
        self.assertEqual(len(sam.edges), 12)

    def test_each_generation_is_a_row_and_a_parent_is_centred_over_its_children(
        self,
    ) -> None:
        sam = family_chart("shemuel2", "3")
        assert sam is not None
        nodes = {n.id: n for n in sam.nodes}
        self.assertEqual(nodes["david"].y, 0)
        self.assertLess(nodes["david"].y, nodes["amnon"].y)
        self.assertEqual(nodes["achinoam"].y, nodes["avigail"].y)
        self.assertEqual(nodes["achinoam"].x, nodes["amnon"].x)
        xs = [
            nodes[k].x
            for k in ("amnon", "kilav", "avshalom", "adoniyah", "shefatya", "yitream")
        ]
        self.assertEqual(xs, sorted(xs))
        self.assertAlmostEqual(
            nodes["david"].x, (nodes["achinoam"].x + nodes["egla"].x) / 2
        )

    def test_a_wide_chart_becomes_an_outline(self) -> None:
        people = [Person(id="root", en="Root")] + [
            Person(id=f"c{i}", en=f"Child {i}", parents=["root"])
            for i in range(MAX_SVG_LEAVES + 1)
        ]
        chart = layout(ChartFile(title_en="Wide", people=people))
        self.assertTrue(chart.as_outline)
        self.assertEqual(len(chart.outline), len(people))
        self.assertEqual(chart.outline[1].depth, 1)

    def test_a_chart_that_does_not_make_sense_is_refused(self) -> None:
        twice = {
            "title_en": "x",
            "people": [{"id": "a", "en": "A"}, {"id": "a", "en": "A"}],
        }
        self.assertIn("twice", validate_chart(json.dumps(twice)))
        missing = {
            "title_en": "x",
            "people": [{"id": "a", "en": "A", "parents": ["b"]}],
        }
        self.assertIn("not in the chart", validate_chart(json.dumps(missing)))
        loop = {
            "title_en": "x",
            "people": [
                {"id": "a", "en": "A", "parents": ["b"]},
                {"id": "b", "en": "B", "parents": ["a"]},
            ],
        }
        self.assertIn("own ancestor", validate_chart(json.dumps(loop)))
        self.assertNotEqual(validate_chart("{}"), "")

    def test_no_chart_for_other_perakim(self) -> None:
        self.assertIsNone(family_chart("ruth", "3"))
        self.assertIsNone(family_chart("ruth", "x"))
        self.assertIsNone(family_chart("nowhere", "4"))
