from importlib import import_module

from django.apps import apps
from django.test import TestCase

from tssite.models import Class, TalmudStudy, Teacher

migration = import_module("tssite.migrations.0034_fix_legacy_data")


def make(**fields: object) -> Class:
    fields.setdefault("division", "mishna")
    fields.setdefault("section", "yoma")
    fields.setdefault("unit", "1")
    return Class.objects.create(**fields)


class FixLegacyDataTests(TestCase):
    def fixed(self, row: Class) -> Class:
        row.refresh_from_db()
        return row

    def test_typos_and_the_two_line_sponsor(self) -> None:
        typo = make(division_sponsor=migration.BUDDY.replace('"', '\\"'))
        comma = make(
            division="torah", section="bereshit", section_sponsor=migration.GINDI_COMMA
        )
        migration.fix(apps)
        self.assertEqual(self.fixed(typo).division_sponsor, migration.BUDDY)
        self.assertEqual(self.fixed(comma).section_sponsor, migration.GINDI_LINES)

    def test_a_sponsor_missing_on_some_rows_is_given_to_all(self) -> None:
        with_sponsor = make(
            segment="nezikin", section="bava-kamma", section_sponsor=migration.ZALTA
        )
        none = make(segment="nezikin", section="bava-kamma", unit="2")
        empty = make(
            segment="nezikin", section="bava-kamma", unit="3", section_sponsor=""
        )
        migration.fix(apps)
        for row in (with_sponsor, none, empty):
            self.assertEqual(self.fixed(row).section_sponsor, migration.ZALTA)

    def test_the_introduction_group_sponsor(self) -> None:
        row = make(
            segment="introduction",
            section="perek-helek",
            segment_sponsor=migration.SEGAL,
        )
        migration.fix(apps)
        self.assertEqual(self.fixed(row).segment_sponsor, migration.SULTAN)

    def test_titles(self) -> None:
        helek = make(
            section="perek-helek", unit="10", unit_title="Perek Helek", part="1"
        )
        king_a = make(
            division="neviim_rishonim",
            section="melachim1",
            unit="22",
            part="a",
            unit_title=migration.KING_22,
        )
        king_b = make(
            division="neviim_rishonim",
            section="melachim1",
            unit="22",
            part="b",
            unit_title="22",
        )
        migration.fix(apps)
        self.assertIsNone(self.fixed(helek).unit_title)
        self.assertEqual(self.fixed(king_a).unit_title, migration.KING_22)
        self.assertEqual(self.fixed(king_b).unit_title, migration.KING_22)

    def test_a_title_typed_into_the_name_moves_to_the_title_of_both_rows(self) -> None:
        kw: dict[str, str] = {
            "division": "parasha",
            "segment": "haftara",
            "section": "shemot",
            "unit": "vaera",
        }
        first = make(
            unit_name=migration.VAERA, unit_title="Vaera", series="first", **kw
        )
        second = make(unit_title="Vaera", series="second", **kw)
        migration.fix(apps)
        for row in (first, second):
            self.assertEqual(self.fixed(row).unit_title, migration.VAERA)
        self.assertIsNone(self.fixed(first).unit_name)

    def test_the_mishna_series_and_the_second_round(self) -> None:
        odd = make(series_sequence=None, series_title="First")
        zero = make(unit="2", series_sequence=0)
        second = make(division="parasha", series="second", series_name="")
        migration.fix(apps)
        self.assertEqual(self.fixed(odd).series_sequence, 1)
        self.assertIsNone(self.fixed(odd).series_title)
        self.assertEqual(self.fixed(zero).series_sequence, 1)
        self.assertEqual(self.fixed(second).series_name, "Second")

    def test_the_talmud_numbers(self) -> None:
        teacher = Teacher.objects.create(
            title="Mr.", fname="J", lname="S", short_bio="s", long_bio="l"
        )
        study = TalmudStudy.objects.create(
            seder="moed",
            seder_sequence=1,
            masechet="shabbat",
            masechet_sequence=-3,
            daf=2,
            teacher=teacher,
            date="2020-01-05T00:00:00Z",
        )
        migration.fix(apps)
        study.refresh_from_db()
        self.assertEqual((study.seder_sequence, study.masechet_sequence), (2, 1))

    def test_running_it_again_changes_nothing(self) -> None:
        make(division_sponsor=migration.BUDDY.replace('"', '\\"'), series_sequence=0)
        migration.fix(apps)
        self.assertEqual(sum(migration.fix(apps).values()), 0)
