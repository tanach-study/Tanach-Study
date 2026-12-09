import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from hdate import HDate

from tssite.library.schemas import DATA_DIR, book_texts
from tssite.models import Schedule, Teacher
from tssite.schedules import holidays
from tssite.testing import make_recording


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
            make_recording(unit=str(n))
        schedule = Schedule.objects.create(
            name="Pesach", start_date=datetime.date(2025, 4, 10)
        )
        with mock.patch("tssite.schedules.models.datetime") as fake:
            fake.date.today.return_value = datetime.date(2025, 4, 22)
            fake.timedelta = datetime.timedelta
            items = schedule.get_classes()
        # Shabbat is Apr 12 and 19; Pesach's yom tov days are Apr 13, 14, 19, 20
        self.assertEqual([d.day for d, _ in items], [10, 11, 15, 16, 17, 18, 21, 22])


class PaceTests(TestCase):
    """Daily Tanach: `pace` perakim a day, a perek counted once however many
    recordings it has."""

    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        # a second teacher's class on perek 2 and a second part of perek 3
        make_recording(unit="2", series="second")
        make_recording(unit="3", part="b")

    def units(self, schedule: Schedule, until: datetime.date) -> list[list[str]]:
        return [
            [r.unit for r in records] for _d, records in schedule.get_classes(until)
        ]

    def test_one_perek_a_day_counts_each_perek_once(self) -> None:
        monday = datetime.date(2026, 11, 23)
        schedule = Schedule.objects.create(name="One", start_date=monday)
        days = self.units(schedule, monday + datetime.timedelta(days=3))
        self.assertEqual(days, [["1"], ["2"], ["3"], ["4"]])

    def test_two_a_day_takes_the_next_two_perakim(self) -> None:
        monday = datetime.date(2026, 11, 23)
        schedule = Schedule.objects.create(name="Daily", start_date=monday, pace=2)
        days = self.units(schedule, monday + datetime.timedelta(days=3))
        self.assertEqual(days, [["1", "2"], ["3", "4"], ["5", "6"], ["7", "8"]])

    def test_the_last_day_holds_what_is_left(self) -> None:
        monday = datetime.date(2026, 11, 23)
        schedule = Schedule.objects.create(name="Daily", start_date=monday, pace=4)
        days = self.units(schedule, monday + datetime.timedelta(days=4))
        self.assertEqual([len(d) for d in days], [4, 4, 2])

    def test_shabbat_and_pauses_do_not_lose_perakim(self) -> None:
        friday = datetime.date(2026, 11, 20)
        schedule = Schedule.objects.create(name="Daily", start_date=friday, pace=2)
        days = schedule.get_classes(friday + datetime.timedelta(days=3))
        self.assertEqual([d.weekday() for d, _ in days], [4, 6, 0])
        self.assertEqual(
            [[r.unit for r in rs] for _d, rs in days],
            [["1", "2"], ["3", "4"], ["5", "6"]],
        )


class AllEndpointTests(TestCase):
    def test_all_lists_classes_without_their_empty_fields(self) -> None:
        teacher = Teacher.objects.create(
            title="Mr.", fname="Jesse", lname="Salem", short_bio="s", long_bio="l"
        )
        make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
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


class AdminTests(TestCase):
    """The admin edits the normalized models (the old tables are no longer listed)."""

    def setUp(self) -> None:
        user = get_user_model().objects.create_superuser("root", "r@example.com", "pw")
        self.client.force_login(user)
        self.recording = make_recording(
            teacher=Teacher.objects.create(
                title="Mr.", fname="J", lname="S", short_bio="s", long_bio="l"
            )
        )

    def test_every_list_page_opens(self) -> None:
        for model in (
            "sponsor",
            "corpus",
            "bookgroup",
            "book",
            "unit",
            "part",
            "series",
            "recording",
            "teacher",
            "schedule",
        ):
            with self.subTest(model=model):
                response = self.client.get(f"/admin/tssite/{model}/")
                self.assertEqual(response.status_code, 200)

    def test_a_recording_opens_with_its_teamim_readings(self) -> None:
        response = self.client.get(
            f"/admin/tssite/recording/{self.recording.pk}/change/"
        )
        self.assertContains(response, "teamim_readings")

    def test_the_old_tables_are_not_in_the_admin(self) -> None:
        for model in ("class", "talmudstudy", "teamim", "talmudsponsor"):
            with self.subTest(model=model):
                self.assertEqual(
                    self.client.get(f"/admin/tssite/{model}/").status_code, 404
                )


class AllEndpointListsEachRecordingOnceTests(TestCase):
    def test_talmud_recordings_are_listed_once_after_the_rest(self) -> None:
        teacher = Teacher.objects.create(
            title="Mr.", fname="J", lname="S", short_bio="s", long_bio="l"
        )
        make_recording(
            division="torah", section="bereshit", unit="noah", teacher=teacher
        )
        make_recording(
            division="talmud",
            segment="zeraim",
            section="berachot",
            unit="2",
            series="",
            teacher=teacher,
        )
        rows = self.client.get("/all").json()
        self.assertEqual([row["division"] for row in rows], ["torah", "talmud"])


class PodcastFeedTests(TestCase):
    def test_each_program_lists_only_its_recordings_with_audio(self) -> None:
        when = datetime.datetime(2024, 3, 1, tzinfo=datetime.UTC)
        mishna = make_recording(
            division="mishna",
            segment="zeraim",
            section="peah",
            section_title="Peah",
            unit="8",
            part="9",
            date=when,
            audio="archives/mishna/zeraim/peah/zeraim-peah-8-9-x.mp3",
        )
        make_recording(division="mishna", section="berachot", unit="1", part="1")
        torah = make_recording(
            division="torah",
            section="shemot",
            section_title="Shemot",
            unit="pekude",
            unit_title="Pekude",
            part="6",
            date=when,
            audio="archives/Torah/Shemot/pekude-6.mp3",
        )
        plus = make_recording(
            division="parasha",
            segment="rashi",
            section="shemot",
            unit="tetzave",
            date=when,
            audio="archives/parasha/rashi/rashi-shemot-tetzave-x.mp3",
        )
        for slug, recording in (
            ("mishna-study", mishna),
            ("parasha-study", torah),
            ("parasha-plus-study", plus),
        ):
            with self.subTest(feed=slug):
                response = self.client.get(f"/feeds/podcast/{slug}")
                self.assertEqual(response.status_code, 200)
                body = response.content.decode()
                self.assertEqual(body.count("<item>"), 1)
                self.assertIn(f"urn:tanachstudy:{slug}:{recording.pk}", body)
                self.assertIn('isPermaLink="false"', body)
                self.assertIn('type="audio/mpeg"', body)
                self.assertIn("https://cdn.tanachstudy.com/", body)
                self.assertIn("<itunes:image", body)
                self.assertIn("<itunes:email>info@tanachstudy.com</itunes:email>", body)

    def test_undated_recordings_are_left_out(self) -> None:
        make_recording(
            division="mishna",
            segment="zeraim",
            section="peah",
            unit="1",
            part="1",
            audio="archives/mishna/zeraim/peah/old.mp3",
        )
        make_recording(
            division="mishna",
            segment="zeraim",
            section="peah",
            unit="1",
            part="2",
            date=datetime.datetime(2024, 3, 1, tzinfo=datetime.UTC),
            audio="archives/mishna/zeraim/peah/new.mp3",
        )
        body = self.client.get("/feeds/podcast/mishna-study").content.decode()
        self.assertEqual(body.count("<item>"), 1)
        self.assertIn("new.mp3", body)
        self.assertNotIn("old.mp3", body)
