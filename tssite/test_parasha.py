"""The daily parasha: the calendar file, the Israel holidays and the day plan."""

import datetime
from itertools import pairwise

from django.test import SimpleTestCase
from hdate import HDate

from tssite.management.commands import _hebcal as hebcal
from tssite.management.commands.generate_parasha_weeks import dump, weeks_from
from tssite.schedules import holidays, parasha
from tssite.schedules.days import DayKind, PartRef
from tssite.schedules.holidays import CALENDARS
from tssite.schedules.weekly import PARASHOT, SHABBAT

D = datetime.date


def week_days(sunday: D) -> list[D]:
    return [sunday + datetime.timedelta(days=n) for n in range(7)]


class WeeksFileTests(SimpleTestCase):
    def test_file_is_what_the_command_writes(self) -> None:
        # Hand edits and a different formatting both fail here
        data = parasha.weeks_file()
        self.assertEqual(dump(data), parasha.WEEKS_FILE.read_text(encoding="utf-8"))

    def test_covers_the_next_year(self) -> None:
        # Fails when the file is running out: raise LAST_YEAR in
        # tssite/schedules/parasha.py, run `manage.py generate_parasha_weeks` and
        # commit the result.
        self.assertGreaterEqual(
            parasha.weeks_file().last, D.today() + datetime.timedelta(days=365)
        )
        self.assertEqual(parasha.weeks_file().last.year, parasha.LAST_YEAR)

    def test_every_week_is_a_shabbat_in_order(self) -> None:
        for calendar in CALENDARS:
            weeks = getattr(parasha.weeks_file(), calendar)
            shabbatot = [w.shabbat for w in weeks]
            with self.subTest(calendar=calendar):
                self.assertTrue(all(s.weekday() == SHABBAT for s in shabbatot))
                self.assertEqual(shabbatot, sorted(set(shabbatot)))
                # no Shabbat is missing
                for before, after in pairwise(shabbatot):
                    self.assertEqual((after - before).days, 7)

    def test_parashot_follow_each_other(self) -> None:
        # The reading goes on from where it stopped, across the yom tov weeks;
        # only Vezot Haberacha (read on Simchat Torah) is not a Shabbat reading.
        for calendar in CALENDARS:
            weeks = [w for w in getattr(parasha.weeks_file(), calendar) if w.parashot]
            for before, after in pairwise(weeks):
                last = PARASHOT.index(before.parashot[-1])
                first = PARASHOT.index(after.parashot[0])
                skips_vezot_haberacha = last == 52 and first == 0
                with self.subTest(calendar=calendar, shabbat=after.shabbat):
                    self.assertTrue(first == (last + 1) % 54 or skips_vezot_haberacha)

    def test_a_double_parasha_has_two_parts_a_day(self) -> None:
        weeks = [w for w in parasha.weeks_file().diaspora if w.is_double]
        self.assertTrue(weeks)
        for week in weeks:
            self.assertEqual(len(week.parashot), 2, week.shabbat)

    def test_dump_and_load_round_trip(self) -> None:
        data = parasha.weeks_file()
        self.assertEqual(parasha.WeeksFile.model_validate_json(dump(data)), data)

    def test_hebcal_items_become_weeks(self) -> None:
        items: list[hebcal.JsonObject] = [
            {
                "date": "2026-12-12",
                "type": "shabbat",
                "parshaNum": 10,
                "name": {"en": "Miketz", "he": "מִקֵּץ"},
                "haftara": "I Kings 3:15-4:1",
                "sephardic": "Zechariah 2:14-4:7",
                "fullkriyah": {
                    "1": {"k": "Genesis", "b": "41:1", "e": "41:14"},
                    "2": {"k": "Genesis", "b": "41:15", "e": "41:38"},
                },
            },
            {
                "date": "2026-09-12",
                "type": "holiday",
                "name": {"en": "Rosh Hashana I", "he": "ראש השנה"},
            },
            {"date": "2026-12-13", "type": "shabbat"},  # not a Saturday
        ]
        miketz, rosh_hashana = weeks_from(items)[1], weeks_from(items)[0]
        self.assertEqual(miketz.parashot, [("bereshit", "miketz")])
        self.assertEqual(miketz.name_he, "מקץ")  # without vowels
        self.assertEqual(miketz.haftara_sephardi, "Zechariah 2:14-4:7")
        self.assertEqual(miketz.aliyot[1], "Genesis 41:15-41:38")
        self.assertTrue(rosh_hashana.is_holiday)
        self.assertEqual(len(weeks_from(items)), 2)


class IsraelHolidaysTests(SimpleTestCase):
    def test_israel_keeps_one_day_of_yom_tov(self) -> None:
        # Pesach 5786: the eighth day, Thursday April 9 2026, is only in the diaspora
        self.assertTrue(holidays.is_holiday_skip(D(2026, 4, 8), "israel"))
        self.assertTrue(holidays.is_holiday_skip(D(2026, 4, 9)))
        self.assertFalse(holidays.is_holiday_skip(D(2026, 4, 9), "israel"))
        # Sukkot and Simchat Torah: Sunday Sept 27 and Sunday Oct 4 2026
        self.assertTrue(holidays.is_holiday_skip(D(2026, 9, 27)))
        self.assertFalse(holidays.is_holiday_skip(D(2026, 9, 27), "israel"))
        self.assertTrue(holidays.is_holiday_skip(D(2026, 10, 4)))
        self.assertFalse(holidays.is_holiday_skip(D(2026, 10, 4), "israel"))

    def test_the_default_is_the_diaspora(self) -> None:
        self.assertEqual(
            holidays.is_holiday_skip(D(2026, 9, 13)),
            holidays.is_holiday_skip(D(2026, 9, 13), "diaspora"),
        )

    def test_israel_agrees_with_hdate_over_two_years(self) -> None:
        day = D(2025, 9, 1)
        while day < D(2027, 9, 1):
            hebrew_date = HDate(day, diaspora=False)
            expected = bool(
                hebrew_date.is_yom_tov
                or (
                    hebrew_date.is_holiday
                    and hebrew_date.holiday_name in ("purim", "tisha_bav")
                )
            )
            with self.subTest(day=day):
                self.assertEqual(holidays.is_holiday_skip(day, "israel"), expected)
            day += datetime.timedelta(days=1)

    def test_holiday_names_in_both_calendars(self) -> None:
        label = parasha.holiday_label
        self.assertEqual(label(D(2026, 4, 9), "diaspora"), ("Pesah", "פסח"))
        self.assertEqual(label(D(2026, 4, 8), "israel"), ("Pesah", "פסח"))
        self.assertIsNone(label(D(2026, 4, 9), "israel"))
        self.assertIsNone(label(D(2026, 12, 9), "diaspora"))


class DailyPlanTests(SimpleTestCase):
    def test_day_numbers_run_sunday_to_shabbat(self) -> None:
        sunday = D(2026, 12, 6)
        self.assertEqual(
            [parasha.day_number(d) for d in week_days(sunday)], [1, 2, 3, 4, 5, 6, 7]
        )

    def test_a_week_runs_sunday_to_shabbat(self) -> None:
        for d in week_days(D(2026, 12, 6)):
            week = parasha.week_for(d)
            assert week is not None
            self.assertEqual(week.shabbat, D(2026, 12, 12))

    def test_day_k_is_part_k(self) -> None:
        for number, d in enumerate(week_days(D(2026, 12, 6))[:6], start=1):
            plan = parasha.daily_plan(d)
            with self.subTest(day=d):
                self.assertEqual(plan.kind, DayKind.LEARN)
                self.assertEqual(plan.parts, (PartRef("bereshit", "miketz", number),))
                self.assertEqual(plan.note, "")

    def test_shabbat_is_the_six_parts_again(self) -> None:
        plan = parasha.daily_plan(D(2026, 12, 12))
        self.assertEqual(plan.kind, DayKind.REVIEW)
        self.assertEqual(
            plan.parts, tuple(PartRef("bereshit", "miketz", k) for k in range(1, 7))
        )
        self.assertEqual(plan.next_day, D(2026, 12, 13))
        self.assertEqual(plan.note, "")

    def test_a_double_parasha_is_two_parts_a_day(self) -> None:
        plan = parasha.daily_plan(D(2026, 4, 22))  # Wednesday: part 4 of both
        self.assertEqual(plan.kind, DayKind.LEARN)
        self.assertEqual(
            plan.parts,
            (PartRef("vayikra", "aharei-mot", 4), PartRef("vayikra", "kedoshim", 4)),
        )
        self.assertEqual(plan.note, "Double parasha: two parts today.")
        review = parasha.daily_plan(D(2026, 4, 25))
        self.assertEqual(len(review.parts), 12)

    def test_the_two_calendars_split_a_double_parasha(self) -> None:
        # Chukat-Balak (June 27 2026) is a double parasha outside Israel only; Israel reads Balak
        thursday = D(2026, 6, 25)
        self.assertEqual(len(parasha.daily_plan(thursday).parts), 2)
        israel = parasha.daily_plan(thursday, "israel")
        self.assertEqual(israel.parts, (PartRef("bemidbar", "balak", 5),))

    def test_a_week_with_a_holiday_shabbat_rests(self) -> None:
        # Rosh Hashana is on Shabbat Sept 12 2026: no parasha that week
        for d in week_days(D(2026, 9, 6)):
            plan = parasha.daily_plan(d)
            with self.subTest(day=d):
                self.assertEqual(plan.kind, DayKind.REST)
                self.assertEqual(plan.parts, ())
                self.assertEqual(
                    plan.next_day, D(2026, 9, 14)
                )  # the 13th is Rosh Hashana II
        self.assertIn(
            "Rosh HaShanah", (parasha.daily_plan(D(2026, 9, 7)).reason or ("",))[0]
        )

    def test_a_weekday_yom_tov_rests_and_is_caught_up_on_shabbat(self) -> None:
        # The eighth day of Pesach, Thursday April 9 2026, is outside Israel only
        diaspora = parasha.daily_plan(D(2026, 4, 9))
        self.assertEqual(diaspora.kind, DayKind.REST)
        self.assertEqual(diaspora.reason, ("Pesah", "פסח"))
        self.assertEqual(diaspora.note, "Catch up on Shabbat.")
        self.assertEqual(diaspora.next_day, D(2026, 4, 10))
        israel = parasha.daily_plan(D(2026, 4, 9), "israel")
        self.assertEqual(israel.kind, DayKind.LEARN)
        self.assertEqual(israel.parts, (PartRef("vayikra", "shemini", 5),))
        # Shabbat is still the review of the whole week
        self.assertEqual(parasha.daily_plan(D(2026, 4, 11)).kind, DayKind.REVIEW)

    def test_a_pure_function_of_the_date(self) -> None:
        # No stored state: asking twice, or out of order, gives the same answer
        days = week_days(D(2026, 12, 6))
        forward = [parasha.daily_plan(d) for d in days]
        backward = [parasha.daily_plan(d) for d in reversed(days)]
        self.assertEqual(forward, list(reversed(backward)))

    def test_beyond_the_file_it_says_so(self) -> None:
        plan = parasha.daily_plan(D(2040, 1, 1))
        self.assertEqual(plan.kind, DayKind.FINISHED)
        self.assertEqual(plan.parts, ())
        self.assertIsNone(parasha.week_for(D(2019, 12, 1)))

    def test_every_day_of_every_year_has_a_plan(self) -> None:
        for calendar in CALENDARS:
            day = D(2026, 1, 1)
            while day < D(2028, 1, 1):
                plan = parasha.daily_plan(day, calendar)
                with self.subTest(day=day, calendar=calendar):
                    if plan.kind is DayKind.LEARN:
                        self.assertIn(len(plan.parts), (1, 2))
                        self.assertEqual(
                            {p.number for p in plan.parts}, {parasha.day_number(day)}
                        )
                    elif plan.kind is DayKind.REVIEW:
                        self.assertEqual(day.weekday(), SHABBAT)
                day += datetime.timedelta(days=1)

    def test_aliyot_stand_in_for_a_missing_part(self) -> None:
        week = parasha.week_for(D(2026, 12, 9))
        assert week is not None
        self.assertEqual(
            week.aliyot_for(1, str.title),
            f"{week.aliyot[0]}, {week.aliyot[1]}".replace("Genesis", "Bereshit"),
        )
        self.assertEqual(
            week.aliyot_for(2, str.title), week.aliyot[2].replace("Genesis", "Bereshit")
        )
        self.assertEqual(
            week.aliyot_for(6, str.title), week.aliyot[6].replace("Genesis", "Bereshit")
        )
