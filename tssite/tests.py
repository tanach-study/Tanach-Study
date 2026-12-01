import datetime
from unittest import mock

from django.test import SimpleTestCase, TestCase
from hdate import HDate

from tssite.library.schemas import DATA_DIR, book_texts
from tssite.models import Class, Schedule, Teacher
from tssite.schedules import holidays


def hdate_says_skip(day: datetime.date) -> bool:
    """The rule as it was written before the table: ask `hdate` about the day."""
    hebrew_date = HDate(day, diaspora=True)
    return bool(
        hebrew_date.is_yom_tov
        or (
            hebrew_date.is_holiday
            and hebrew_date.holiday_name in ("purim", "tisha_bav")
        )
    )


def days(start: datetime.date, count: int) -> list[datetime.date]:
    return [start + datetime.timedelta(days=n) for n in range(count)]


class SkipDaysTableTests(SimpleTestCase):
    def test_file_is_what_the_command_would_write(self) -> None:
        first, last, table = holidays.skip_table()
        fresh = holidays.compute_skip_days(first.year, last.year)
        self.assertEqual(table, frozenset(fresh))
        self.assertEqual(
            (first.year, last.year), (holidays.FIRST_YEAR, holidays.LAST_YEAR)
        )

    def test_table_covers_the_next_year(self) -> None:
        # Fails when the file is running out: run `manage.py generate_skip_days`
        # (after raising LAST_YEAR in tssite/holidays.py) and commit the result.
        _, last, _ = holidays.skip_table()
        self.assertGreaterEqual(
            last, datetime.date.today() + datetime.timedelta(days=365)
        )

    def test_table_agrees_with_hdate(self) -> None:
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

    def test_known_days(self) -> None:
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

    def test_dates_beyond_the_table_still_work(self) -> None:
        # Rosh Hashana 5801 is in September 2040, past the file's last year
        beyond = [d for d in days(datetime.date(2040, 9, 1), 40) if hdate_says_skip(d)]
        self.assertTrue(beyond)
        self.assertGreater(beyond[0], holidays.skip_table()[1])
        for day in beyond:
            self.assertTrue(holidays.is_holiday_skip(day), day)
        self.assertFalse(holidays.is_holiday_skip(datetime.date(2040, 9, 2)))


class GetClassesTests(TestCase):
    def test_schedule_skips_shabbat_and_yom_tov(self) -> None:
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
        with mock.patch("tssite.schedules.models.datetime") as fake:
            fake.date.today.return_value = datetime.date(2025, 4, 22)
            fake.timedelta = datetime.timedelta
            items = schedule.get_classes()
        # Shabbat is Apr 12 and 19; Pesach's yom tov days are Apr 13, 14, 19, 20
        self.assertEqual([d.day for d, _ in items], [10, 11, 15, 16, 17, 18, 21, 22])


class AllEndpointTests(TestCase):
    def test_all_lists_classes_without_their_empty_fields(self) -> None:
        teacher = Teacher.objects.create(
            title="Mr.", fname="Jesse", lname="Salem", short_bio="s", long_bio="l"
        )
        Class.objects.create(
            division="torah",
            division_sequence=1,
            section="bereshit",
            section_title="Bereshit",
            section_sponsor="",
            unit="noah",
            teacher=teacher,
        )
        response = self.client.get("/all")
        self.assertEqual(response.status_code, 200)
        (row,) = response.json()
        self.assertEqual(row["division"], "torah")
        self.assertEqual(row["section_title"], "Bereshit")
        self.assertNotIn("section_sponsor", row)
        self.assertEqual(row["teacher_lname"], "Salem")


class TextFileTests(SimpleTestCase):
    """Every Hebrew and English text file parses into its schema."""

    def test_text_files_parse(self) -> None:
        for group in ("tanach", "mishna"):
            for path in sorted((DATA_DIR / group).glob("*.json")):
                with self.subTest(path=path.name):
                    self.assertTrue(book_texts(group, path.stem))
