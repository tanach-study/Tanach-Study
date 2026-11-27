import datetime
from unittest import mock

from django.test import SimpleTestCase, TestCase
from hdate import HDate

from tssite import holidays
from tssite.models import Class, Schedule


def hdate_says_skip(day):
    """The rule as it was written before the table: ask `hdate` about the day."""
    hebrew_date = HDate(day, diaspora=True)
    return bool(
        hebrew_date.is_yom_tov
        or (
            hebrew_date.is_holiday
            and hebrew_date.holiday_name in ("purim", "tisha_bav")
        )
    )


def days(start, count):
    return [start + datetime.timedelta(days=n) for n in range(count)]


class SkipDaysTableTests(SimpleTestCase):
    def test_file_is_what_the_command_would_write(self):
        first, last, table = holidays._table()
        fresh = holidays.compute_skip_days(first.year, last.year)
        self.assertEqual(table, frozenset(fresh))
        self.assertEqual(
            (first.year, last.year), (holidays.FIRST_YEAR, holidays.LAST_YEAR)
        )

    def test_table_covers_the_next_year(self):
        # Fails when the file is running out: run `manage.py generate_skip_days`
        # (after raising LAST_YEAR in tssite/holidays.py) and commit the result.
        _, last, _ = holidays._table()
        self.assertGreaterEqual(
            last, datetime.date.today() + datetime.timedelta(days=365)
        )

    def test_table_agrees_with_hdate(self):
        # Rosh Hashana to Chanuka, then Purim and Pesach
        for start, count in (
            (datetime.date(2025, 9, 15), 90),
            (datetime.date(2026, 3, 1), 60),
        ):
            for day in days(start, count):
                with self.subTest(day=day):
                    self.assertEqual(
                        holidays.is_holiday_skip(day), hdate_says_skip(day)
                    )

    def test_known_days(self):
        for day in (
            datetime.date(2026, 3, 3),  # Purim
            datetime.date(2026, 4, 2),  # first day of Pesach
            datetime.date(2025, 10, 2),  # Yom Kippur
            datetime.date(2025, 8, 3),  # Tisha B'Av
        ):
            self.assertTrue(holidays.is_holiday_skip(day), day)
        for day in (
            datetime.date(2026, 4, 5),  # chol hamoed
            datetime.date(2026, 3, 4),
            datetime.date(2025, 12, 17),  # Chanuka is not a day off
        ):
            self.assertFalse(holidays.is_holiday_skip(day), day)

    def test_dates_beyond_the_table_still_work(self):
        # Rosh Hashana 5801 is in September 2040, past the file's last year
        beyond = [d for d in days(datetime.date(2040, 9, 1), 40) if hdate_says_skip(d)]
        self.assertTrue(beyond)
        self.assertGreater(beyond[0], holidays._table()[1])
        for day in beyond:
            self.assertTrue(holidays.is_holiday_skip(day), day)
        self.assertFalse(holidays.is_holiday_skip(datetime.date(2040, 9, 2)))


class GetClassesTests(TestCase):
    def test_schedule_skips_shabbat_and_yom_tov(self):
        for n in range(1, 21):
            Class.objects.create(
                division="neviim_rishonim",
                division_sequence=2,
                section="yehoshua",
                section_title="Yehoshua",
                unit=str(n),
            )
        schedule = Schedule.objects.create(
            name="Pesach", start_date=datetime.date(2025, 4, 10)
        )
        with mock.patch("tssite.models.datetime") as fake:
            fake.date.today.return_value = datetime.date(2025, 4, 22)
            fake.timedelta = datetime.timedelta
            items = schedule.get_classes()
        # Shabbat is Apr 12 and 19; Pesach's yom tov days are Apr 13, 14, 19, 20
        self.assertEqual([d.day for d, _ in items], [10, 11, 15, 16, 17, 18, 21, 22])
