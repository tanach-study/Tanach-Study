"""Daf Yomi: the cycle from Hebcal's file, and which recording each daf starts with."""

import datetime
import itertools

from django.test import SimpleTestCase, TestCase

from tssite.catalog.api import talmud
from tssite.management.commands._hebcal import JsonObject
from tssite.management.commands.generate_daf_yomi import dump, runs_from
from tssite.people.api import Teacher
from tssite.schedules import daf_yomi
from tssite.testing import make_recording

D = datetime.date


class DafYomiFileTests(SimpleTestCase):
    def test_file_is_what_the_command_writes(self) -> None:
        # Hand edits and a different formatting both fail here
        data = daf_yomi.load()
        self.assertEqual(dump(data), daf_yomi.DAF_YOMI_FILE.read_text(encoding="utf-8"))

    def test_covers_the_next_year(self) -> None:
        # Fails when the file is running out: raise LAST_YEAR in
        # tssite/schedules/daf_yomi.py, run `manage.py generate_daf_yomi` and
        # commit the result.
        data = daf_yomi.load()
        self.assertGreaterEqual(data.last, D.today() + datetime.timedelta(days=365))
        self.assertEqual(data.runs[-1].end, data.last)

    def test_runs_follow_each_other_day_by_day(self) -> None:
        runs = daf_yomi.load().runs
        self.assertEqual(runs[0].start, daf_yomi.load().first)
        for before, after in itertools.pairwise(runs):
            self.assertEqual(before.end + datetime.timedelta(days=1), after.start)

    def test_the_cycle_repeats_every_2711_days(self) -> None:
        cycle = datetime.timedelta(days=daf_yomi.CYCLE_DAYS)
        for n in range(0, 4000, 7):
            day = D(2020, 1, 1) + datetime.timedelta(days=n)
            a, b = daf_yomi.daf_yomi(day), daf_yomi.daf_yomi(day + cycle)
            self.assertEqual((a.masechet, a.daf), (b.masechet, b.daf))

    def test_known_days(self) -> None:
        # Hebcal's answers, including days outside the file
        for day, masechet, daf in (
            (D(2020, 1, 5), "Berachot", 2),  # the 14th cycle began
            (D(2026, 12, 30), "Temurah", 10),
            (D(2027, 3, 13), "Kinnim", 23),
            (D(2027, 6, 8), "Berachot", 2),  # the 15th
            (D(2019, 1, 1), "Chullin", 35),
            (D(2040, 1, 1), "Sanhedrin", 71),
        ):
            with self.subTest(day=day):
                found = daf_yomi.daf_yomi(day)
                self.assertEqual((found.masechet, found.daf), (masechet, daf))
        self.assertEqual(daf_yomi.daf_yomi(D(2026, 12, 30)).hebrew_label, "תמורה י׳")

    def test_hebrew_numbers(self) -> None:
        for number, letters in (
            (2, "ב׳"),
            (15, "ט״ו"),
            (16, "ט״ז"),
            (23, "כ״ג"),
            (100, "ק׳"),
            (116, "קט״ז"),
            (176, "קע״ו"),
        ):
            self.assertEqual(daf_yomi.hebrew_number(number), letters)

    def test_every_masechet_of_the_cycle_is_mapped_to_the_site(self) -> None:
        names = {run.masechet for run in daf_yomi.load().runs}
        self.assertEqual(names, set(talmud.DAF_YOMI_MASECHTOT))


# The masechet slugs the live site's /talmud-study/parts/ links to (Eduyot has no
# Gemara, so it is not in the cycle)
LIVE_SLUGS = [
    "berachot",
    "shabbat",
    "eruvin",
    "pesahim",
    "shekalim",
    "yoma",
    "sukka",
    "beitza",
    "rosh-hashana",
    "taanit",
    "megilla",
    "moed-katan",
    "hagiga",
    "yevamot",
    "ketubot",
    "nedarim",
    "nazir",
    "sotah",
    "gittin",
    "kiddushin",
    "bava-kamma",
    "bava-metzia",
    "bava-batra",
    "sanhedrin",
    "makkot",
    "shevuot",
    "avoda-zara",
    "horayot",
    "zevachim",
    "menahot",
    "hullin",
    "bekhorot",
    "arakhin",
    "temurah",
    "keritot",
    "meila",
    "tamid",
    "niddah",
]


class LiveSlugTests(SimpleTestCase):
    def test_every_live_masechet_slug_is_in_the_cycle_table(self) -> None:
        known = {slug for m in talmud.DAF_YOMI_MASECHTOT.values() for slug in m.slugs}
        self.assertEqual([s for s in LIVE_SLUGS if s not in known], [])


class RunsFromTests(SimpleTestCase):
    def _item(self, date: str, title: str, hebrew: str) -> JsonObject:
        return {"date": date, "title": title, "hebrew": hebrew, "category": "dafyomi"}

    def test_consecutive_dapim_make_one_run(self) -> None:
        runs = runs_from(
            [
                self._item("2027-03-12", "Meilah 22", "מעילה דף כ״ב"),
                self._item("2027-03-10", "Meilah 20", "מעילה דף כ׳"),
                self._item("2027-03-11", "Meilah 21", "מעילה דף כ״א"),
                self._item("2027-03-13", "Kinnim 23", "קינים דף כ״ג"),
                {"date": "2027-03-13", "title": "Shabbat Zachor", "category": "x"},
            ]
        )
        self.assertEqual(
            [(r.start, r.masechet, r.hebrew, r.first, r.last) for r in runs],
            [
                (D(2027, 3, 10), "Meilah", "מעילה", 20, 22),
                (D(2027, 3, 13), "Kinnim", "קינים", 23, 23),
            ],
        )


class DafYomiRecordsTests(TestCase):
    def _daf(self, teacher: Teacher | None, section: str = "temura") -> None:
        make_recording(
            division="talmud",
            segment="kadashim",
            section=section,
            section_title="Temurah",
            unit="10",
            teacher=teacher,
            audio="a.mp3",
        )

    def test_salem_reads_first_wherever_he_was_recorded(self) -> None:
        other = Teacher.objects.create(
            title="R.", fname="David", lname="Other", short_bio="", long_bio=""
        )
        salem = Teacher.objects.create(
            title="R.", fname="Joseph", lname="Salem", short_bio="", long_bio=""
        )
        self._daf(other)
        self._daf(salem)
        records = talmud.daf_yomi_records("Temurah", 10)
        self.assertEqual([r.teacher for r in records], [salem, other])
        page = talmud.daf_records("kadashim", "temura", "10")
        self.assertEqual(page[0].teacher, salem)

    def test_hebcals_spelling_of_the_slug_is_found_too(self) -> None:
        self._daf(None, section="temurah")
        self.assertEqual(len(talmud.daf_yomi_records("Temurah", 10)), 1)
        self.assertEqual(talmud.daf_yomi_records("Temurah", 11), [])
        self.assertEqual(talmud.daf_yomi_records("Nowhere", 10), [])

    def test_sefaria_links(self) -> None:
        self.assertEqual(
            talmud.daf_yomi_sefaria("Baba Kamma", 5),
            "https://www.sefaria.org/Bava_Kamma.5a?lang=bi",
        )
        self.assertEqual(
            talmud.daf_yomi_sefaria("Shekalim", 5),
            "https://www.sefaria.org/Jerusalem_Talmud_Shekalim?lang=bi",
        )
