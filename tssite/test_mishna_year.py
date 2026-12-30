import datetime

from django.test import SimpleTestCase

from tssite.schedules.api import (
    SkipRules,
    all_mishnayot,
    mishna_end_date,
    mishna_plan,
    mishna_year_pace,
)

START = datetime.date(2027, 1, 3)  # a Sunday
EVERY_DAY = SkipRules(skip=frozenset())
DEFAULT = SkipRules()


class MishnaYearTests(SimpleTestCase):
    def test_every_mishna_in_order(self) -> None:
        refs = all_mishnayot()
        self.assertEqual(len(refs), 4187)
        self.assertEqual(
            (refs[0].masechet, refs[0].perek, refs[0].mishna), ("berachot", 1, 1)
        )
        self.assertEqual(refs[-1].masechet, "oktzin")
        self.assertEqual(len({(r.masechet, r.perek, r.mishna) for r in refs}), 4187)

    def test_the_year_pace_ends_within_a_year(self) -> None:
        for rules in (DEFAULT, EVERY_DAY):
            pace = mishna_year_pace(START, rules)
            end = mishna_end_date(START, pace, rules)
            self.assertLess(end, START + datetime.timedelta(days=365))
            # one fewer a day would not finish in time
            later = mishna_end_date(START, pace - 1, rules)
            self.assertGreaterEqual(later, START + datetime.timedelta(days=365))
        self.assertEqual(mishna_year_pace(START, EVERY_DAY), 12)
        self.assertEqual(mishna_year_pace(START, DEFAULT), 14)

    def test_a_chosen_amount_shows_its_end_date(self) -> None:
        # 4187 mishnayot at 20 a day is 210 learning days
        end = mishna_end_date(START, 20, EVERY_DAY)
        self.assertEqual(end, START + datetime.timedelta(days=209))

    def test_each_day_brings_the_next_mishnayot_grouped_by_perek(self) -> None:
        first = mishna_plan(START, START, 10, EVERY_DAY)
        self.assertEqual(
            [r.label for r in first.ranges], ["Berachot 1:1–5", "Berachot 2:1–5"]
        )
        self.assertEqual(first.ranges[0].url, "/mishna-study/perek/zeraim/berachot/1/")
        second = mishna_plan(START + datetime.timedelta(days=1), START, 10, EVERY_DAY)
        self.assertEqual(second.ranges[0].label, "Berachot 2:6–8")

    def test_shabbat_and_holidays_pause_the_plan(self) -> None:
        friday = START + datetime.timedelta(days=5)
        shabbat = friday + datetime.timedelta(days=1)
        sunday = shabbat + datetime.timedelta(days=1)
        self.assertEqual(mishna_plan(shabbat, START, 10, DEFAULT).ranges, ())
        self.assertEqual(
            mishna_plan(shabbat, START, 10, DEFAULT).note, "No mishnayot today"
        )
        # Sunday picks up where Friday stopped
        friday_refs = mishna_plan(friday, START, 10, DEFAULT).ranges
        sunday_refs = mishna_plan(sunday, START, 10, DEFAULT).ranges
        self.assertNotEqual(friday_refs, sunday_refs)
        self.assertEqual(
            mishna_plan(sunday, START, 10, DEFAULT).ranges,
            mishna_plan(shabbat, START, 10, EVERY_DAY).ranges,
        )
        # Pesah 2027 (April 22) has no mishnayot, unless the learner learns every day
        pesah = datetime.date(2027, 4, 22)
        self.assertEqual(mishna_plan(pesah, START, 10, DEFAULT).ranges, ())
        self.assertNotEqual(mishna_plan(pesah, START, 10, EVERY_DAY).ranges, ())

    def test_before_the_start_and_after_the_end(self) -> None:
        before = mishna_plan(START - datetime.timedelta(days=1), START, 10, DEFAULT)
        self.assertEqual(before.ranges, ())
        self.assertEqual(before.note, "Starts Sunday, January 3")
        end = mishna_end_date(START, 30, DEFAULT)
        last = mishna_plan(end, START, 30, DEFAULT)
        self.assertEqual(last.ranges[-1].label, "Oktzin 3:1–12")
        self.assertEqual(last.percent, 100)
        after = mishna_plan(end + datetime.timedelta(days=1), START, 30, DEFAULT)
        self.assertEqual(after.ranges, ())
        self.assertIn("finished", after.note)
