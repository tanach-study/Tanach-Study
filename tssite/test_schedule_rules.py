"""The options a schedule has for which days it skips, and the Shnayim Layom Program's
calendar for the daily Tanach."""

import datetime
import json
from pathlib import Path
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import SimpleTestCase, TestCase

from tssite.admin import ScheduleForm
from tssite.models import Schedule
from tssite.schedules import daily, holidays
from tssite.schedules.api import SkipRules
from tssite.testing import make_recording

FIXTURE = Path(__file__).resolve().parent / "testdata" / "shnayim_layom_5787.json"

# The sefarim of Neviim and Ketuvim in the order of the calendar, as it names them,
# with the slug the site uses and the number of perakim.
BOOKS = [
    ("Yehoshua", "yehoshua", 24),
    ("Shoftim", "shofetim", 21),
    ("Shmuel Alef", "shmuel-i", 31),
    ("Shmuel Bet", "shmuel-ii", 24),
    ("Melakhim Alef", "melachim-i", 22),
    ("Melakhim Bet", "melachim-ii", 25),
    ("Yeshayahu", "yeshayahu", 66),
    ("Yirmiyahu", "yirmiyahu", 52),
    ("Yechezkel", "yechezkel", 48),
    ("Hoshea", "hoshea", 14),
    ("Yoel", "yoel", 4),
    ("Amos", "amos", 9),
    ("Ovadyah", "ovadya", 1),
    ("Yonah", "yona", 4),
    ("Mikhah", "micha", 7),
    ("Nachum", "nachum", 3),
    ("Chavakuk", "chavakuk", 3),
    ("Tzefanyah", "tzefania", 3),
    ("Chaggai", "chagai", 2),
    ("Zekharyah", "zecharya", 14),
    ("Malakhi", "malachi", 3),
    ("Tehillim", "tehillim", 150),
    ("Mishlei", "mishlei", 31),
    ("Iyov", "iyov", 42),
    ("Shir HaShirim", "shir-hashirim", 8),
    ("Rut", "rut", 4),
    ("Eikhah", "eicha", 5),
    ("Kohelet", "kohelet", 12),
    ("Ester", "esther", 10),
    ("Daniel", "daniel", 12),
    ("Ezra", "ezra", 10),
    ("Nechemyah", "nechemya", 13),
    ("Divrei HaYamim Alef", "divrei-hayamim-i", 29),
    ("Divrei HaYamim Bet", "divrei-hayamim-ii", 36),
]
NAME = {slug: name for name, slug, _ in BOOKS}
CATALOG = [(slug, str(n)) for _, slug, count in BOOKS for n in range(1, count + 1)]


def written(perakim: tuple[tuple[str, str], ...]) -> str:
    """Two perakim the way the calendar writes them."""
    (first_book, first), (second_book, second) = perakim
    if first_book == second_book:
        return f"{NAME[first_book]} {first}–{second}"
    return f"{NAME[first_book]} {first} – {NAME[second_book]} {second}"


class SkipRulesTests(SimpleTestCase):
    def test_the_defaults_are_how_schedules_have_always_run(self) -> None:
        rules = SkipRules()
        day = datetime.date(2020, 1, 1)
        while day <= datetime.date(2031, 12, 31):
            old = day.weekday() == 5 or holidays.is_holiday_skip(day)
            self.assertEqual(rules.skips(day), old, day)
            day += datetime.timedelta(days=1)

    def test_the_tables_are_what_the_command_would_write(self) -> None:
        for calendar in holidays.CALENDARS:
            first, last, table = holidays.skip_table(calendar)
            fresh = holidays.compute_skip_days(first.year, last.year, calendar)
            self.assertEqual(table, frozenset(fresh), calendar)

    def test_israel_keeps_one_day_of_yom_tov(self) -> None:
        second_day = datetime.date(2026, 10, 4)  # Simchat Torah in the diaspora
        self.assertTrue(SkipRules().skips(second_day))
        self.assertFalse(SkipRules(calendar="israel").skips(second_day))
        first_day = datetime.date(2026, 10, 3)  # Shemini Atzeret, and Shabbat
        self.assertTrue(
            SkipRules(calendar="israel", skip=frozenset({"shemini_atzeret"})).skips(
                first_day
            )
        )
        # every Israel day is a diaspora day
        _, _, israel = holidays.skip_table("israel")
        _, _, diaspora = holidays.skip_table("diaspora")
        self.assertLess(israel, diaspora)

    def test_each_type_of_day_is_its_own_option(self) -> None:
        cases = {
            "shabbat": datetime.date(2026, 12, 12),
            "rosh_hashanah": datetime.date(2026, 9, 12),
            "yom_kippur": datetime.date(2026, 9, 21),
            "sukkot": datetime.date(2026, 9, 26),
            "chol_hamoed_sukkot": datetime.date(2026, 9, 29),
            "shemini_atzeret": datetime.date(2026, 10, 3),
            "simchat_torah": datetime.date(2026, 10, 4),
            "purim": datetime.date(2026, 3, 3),
            "pesach": datetime.date(2026, 4, 2),
            "chol_hamoed_pesach": datetime.date(2026, 4, 5),
            "shavuot": datetime.date(2026, 5, 22),
            "tisha_bav": datetime.date(2026, 7, 23),
        }
        self.assertEqual(set(cases), set(holidays.DAY_TYPE_KEYS))
        for kind, day in cases.items():
            with self.subTest(kind=kind):
                rules = SkipRules(skip=frozenset({kind}))
                self.assertTrue(rules.skips(day))
                self.assertFalse(SkipRules(skip=frozenset()).skips(day))
                for other, other_day in cases.items():
                    # Shabbat 12 December is the only day that is also a Shabbat
                    if other != kind and other_day.weekday() != 5:
                        self.assertFalse(rules.skips(other_day), other)

    def test_a_holiday_on_shabbat_is_skipped_for_either(self) -> None:
        day = datetime.date(2026, 10, 3)  # Shemini Atzeret falls on Shabbat
        self.assertTrue(SkipRules(skip=frozenset({"shabbat"})).skips(day))
        self.assertTrue(SkipRules(skip=frozenset({"shemini_atzeret"})).skips(day))
        self.assertFalse(SkipRules(skip=frozenset({"purim"})).skips(day))

    def test_chol_hamoed_is_not_skipped_by_default(self) -> None:
        for day in (datetime.date(2026, 4, 5), datetime.date(2026, 9, 29)):
            self.assertFalse(SkipRules().skips(day))
            self.assertTrue(SkipRules(skip=frozenset(holidays.CHOL_HAMOED)).skips(day))

    def test_the_default_list_is_what_schedules_always_skipped(self) -> None:
        self.assertEqual(
            set(holidays.DEFAULT_SKIP),
            {"shabbat", "purim", "tisha_bav", *holidays.YOM_TOV},
        )
        self.assertFalse(set(holidays.CHOL_HAMOED) & set(holidays.DEFAULT_SKIP))


class ScheduleOptionsTests(TestCase):
    MONDAY = datetime.date(2026, 11, 23)

    def setUp(self) -> None:
        for n in range(1, 30):
            make_recording(unit=str(n))

    def dates(self, skip_days: str | None = None) -> list[int]:
        schedule = Schedule.objects.create(name="S", start_date=self.MONDAY)
        if skip_days is not None:
            schedule.skip_days = skip_days
            schedule.save()
        until = self.MONDAY + datetime.timedelta(days=7)
        return [d.day for d, _ in schedule.get_classes(until)]

    def test_a_new_schedule_skips_shabbat_as_before(self) -> None:
        self.assertEqual(self.dates(), [23, 24, 25, 26, 27, 29, 30])

    def test_shabbat_can_be_a_study_day(self) -> None:
        self.assertEqual(self.dates(skip_days=""), [23, 24, 25, 26, 27, 28, 29, 30])

    def test_an_unknown_type_of_day_is_refused(self) -> None:
        schedule = Schedule(name="S", start_date=self.MONDAY, skip_days="shabbat,xyz")
        with self.assertRaisesMessage(ValidationError, "xyz"):
            schedule.full_clean()

    def test_the_admin_form_expands_the_group_shortcuts(self) -> None:
        def form(**data: object) -> ScheduleForm:
            return ScheduleForm(
                {
                    "name": "S",
                    "start_date": "2026-11-23",
                    "pace": 1,
                    "calendar": "israel",
                    **data,
                }
            )

        plain = form(skip_days=["shabbat", "tisha_bav"])
        self.assertTrue(plain.is_valid(), plain.errors)
        self.assertEqual(plain.cleaned_data["skip_days"], "shabbat,tisha_bav")

        grouped = form(skip_days=["tisha_bav"], also_skip=["yom_tov", "chol_hamoed"])
        self.assertTrue(grouped.is_valid(), grouped.errors)
        self.assertEqual(
            grouped.cleaned_data["skip_days"],
            "rosh_hashanah,yom_kippur,sukkot,chol_hamoed_sukkot,shemini_atzeret,"
            "simchat_torah,pesach,chol_hamoed_pesach,shavuot,tisha_bav",
        )
        saved = grouped.save()
        self.assertEqual(saved.calendar, "israel")
        self.assertIn("pesach", saved.skip_day_types)

    def test_a_row_the_previous_version_inserts_keeps_the_old_rules(self) -> None:
        # the previous version's code does not know the new columns
        with connection.cursor() as cursor:
            cursor.execute(
                "insert into tssite_schedule (id, name, start_date)"
                " values ('0123456789abcdef0123456789abcdef', 'Old', '2026-11-23')"
            )
        schedule = Schedule.objects.get(name="Old")
        self.assertEqual(schedule.skip_rules, SkipRules())
        self.assertEqual(schedule.pace, 1)


class DailyTanachCalendarTests(SimpleTestCase):
    """The daily Tanach matches the Shnayim Layom Program's calendar, day by day."""

    def setUp(self) -> None:
        patcher = mock.patch.object(daily, "schedule_perakim", return_value=CATALOG)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.start = datetime.date(2026, 10, 3)
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.calendar = {
            datetime.date.fromisoformat(d): text for d, text in data["days"].items()
        }

    def test_the_cycle_starts_where_the_settings_say(self) -> None:
        from django.conf import settings

        self.assertEqual(settings.DAILY_TANACH_START, self.start)

    def test_every_day_of_the_calendar_matches(self) -> None:
        # 386 days: the cycle, then the blank days of Tishrei, then Simchat Torah 5788
        day, checked = self.start, 0
        while day in self.calendar:
            plan = daily.plan_for(day, self.start)
            actual = written(plan.perakim) if plan.perakim else ""
            self.assertEqual(actual, self.calendar[day], day)
            checked += 1
            day += datetime.timedelta(days=1)
        self.assertEqual(checked, 386)
        self.assertEqual(
            self.calendar[datetime.date(2027, 10, 9)], "Divrei HaYamim Bet 35–36"
        )

    def test_shabbat_yom_tov_and_purim_are_study_days(self) -> None:
        for day in (
            datetime.date(2026, 10, 3),  # Shabbat and Shemini Atzeret
            datetime.date(2026, 12, 12),  # Shabbat
            datetime.date(2027, 3, 24),  # Shushan Purim
            datetime.date(2027, 4, 22),  # Pesach
            datetime.date(2027, 10, 2),  # Rosh Hashanah and Shabbat
        ):
            with self.subTest(day=day):
                self.assertTrue(daily.plan_for(day, self.start).perakim)

    def test_only_tisha_bav_has_no_class(self) -> None:
        tisha_bav = datetime.date(2027, 8, 12)
        self.assertEqual(self.calendar[tisha_bav], "")
        self.assertEqual(daily.plan_for(tisha_bav, self.start).perakim, ())
        skipped = [
            d
            for d in self.calendar
            if d <= datetime.date(2027, 10, 9) and not daily.is_learning_day(d)
        ]
        self.assertEqual(skipped, [tisha_bav])  # the only day off in the cycle

    def test_after_the_last_perek_it_waits_for_simchat_torah(self) -> None:
        last = datetime.date(2027, 10, 9)
        self.assertEqual(
            written(daily.plan_for(last, self.start).perakim),
            "Divrei HaYamim Bet 35–36",
        )
        for day in (datetime.date(2027, 10, 10), datetime.date(2027, 10, 22)):
            plan = daily.plan_for(day, self.start)
            self.assertEqual(plan.perakim, ())
            self.assertEqual(plan.note, "The next cycle starts October 23")
        restart = daily.plan_for(datetime.date(2027, 10, 23), self.start)
        self.assertEqual(written(restart.perakim), "Yehoshua 1–2")
        again = daily.plan_for(datetime.date(2027, 10, 24), self.start)
        self.assertEqual(written(again.perakim), "Yehoshua 3–4")
