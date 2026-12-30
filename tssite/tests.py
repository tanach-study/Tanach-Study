import datetime
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from hdate import HDate

from tssite.catalog.api import schedule_lesson_count, schedule_lessons
from tssite.library.schemas import DATA_DIR, book_texts
from tssite.models import Schedule, SchedulePause, Series, Teacher
from tssite.schedules import holidays
from tssite.schedules.holidays import schedule_today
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
        items = schedule.get_classes(datetime.date(2025, 4, 22))
        # Shabbat is Apr 12 and 19; Pesach's yom tov days are Apr 13, 14, 19, 20
        self.assertEqual([d.day for d, _ in items], [10, 11, 15, 16, 17, 18, 21, 22])


class PaceTests(TestCase):
    """`pace` classes a day; one day per recording, introductions included."""

    MONDAY = datetime.date(2026, 11, 23)

    def setUp(self) -> None:
        make_recording(unit="0")  # the introduction
        for n in range(1, 8):
            make_recording(unit=str(n))
        make_recording(unit="3", part="b")  # a second part of perek 3

    def units(self, schedule: Schedule, days: int) -> list[list[str]]:
        until = self.MONDAY + datetime.timedelta(days=days)
        return [
            [f"{r.unit}{r.part or ''}" for r in records]
            for _d, records in schedule.get_classes(until)
        ]

    def test_pace_one_is_a_class_a_day_with_intro_and_parts(self) -> None:
        schedule = Schedule.objects.create(name="One", start_date=self.MONDAY)
        self.assertEqual(
            self.units(schedule, 6),
            [["0"], ["1"], ["2"], ["3"], ["3b"], ["4"]],
        )

    def test_two_a_day_takes_the_next_two_classes(self) -> None:
        schedule = Schedule.objects.create(name="Daily", start_date=self.MONDAY, pace=2)
        self.assertEqual(
            self.units(schedule, 3), [["0", "1"], ["2", "3"], ["3b", "4"], ["5", "6"]]
        )

    def test_the_last_day_holds_what_is_left(self) -> None:
        schedule = Schedule.objects.create(name="Daily", start_date=self.MONDAY, pace=4)
        self.assertEqual([len(d) for d in self.units(schedule, 4)], [4, 4, 1])

    def test_shabbat_does_not_lose_classes(self) -> None:
        friday = datetime.date(2026, 11, 20)
        schedule = Schedule.objects.create(name="Daily", start_date=friday, pace=2)
        days = schedule.get_classes(friday + datetime.timedelta(days=3))
        self.assertEqual([d.weekday() for d, _ in days], [4, 6, 0])
        self.assertEqual(sum(len(rs) for _d, rs in days), 6)


class RecordingSelectionTests(TestCase):
    """A part is one day however many recordings it has: the lowest series
    sequence, then the lowest id."""

    def test_a_rerecording_does_not_add_a_day(self) -> None:
        make_recording(unit="1", series="second")  # lower id, later series
        first = make_recording(unit="1", series="first")
        make_recording(unit="1", series="first")  # same series, higher id
        make_recording(unit="2")
        Series.objects.filter(slug="first").update(sequence=1)
        Series.objects.filter(slug="second").update(sequence=2)
        lessons = schedule_lessons(10)
        self.assertEqual([r.unit for r in lessons], ["1", "2"])
        self.assertEqual(lessons[0].id, first.id)
        self.assertEqual(schedule_lesson_count(), 2)

    def test_the_lowest_id_breaks_a_tie_in_series(self) -> None:
        a = make_recording(unit="1")
        make_recording(unit="1")
        self.assertEqual(schedule_lessons(10)[0].id, a.id)


class SchedulePauseTests(TestCase):
    def setUp(self) -> None:
        self.start = datetime.date(2026, 11, 1)
        self.schedule = Schedule.objects.create(name="S", start_date=self.start)

    def pause(self, first: int, last: int) -> SchedulePause:
        return SchedulePause(
            schedule=self.schedule,
            start_date=datetime.date(2026, 11, first),
            end_date=datetime.date(2026, 11, last),
        )

    def test_a_good_pause_is_valid(self) -> None:
        self.pause(16, 19).full_clean()
        self.pause(16, 16).full_clean()

    def test_a_pause_cannot_end_before_it_starts(self) -> None:
        with self.assertRaisesMessage(ValidationError, "cannot end before"):
            self.pause(19, 16).full_clean()

    def test_a_pause_cannot_start_before_the_schedule(self) -> None:
        early = SchedulePause(
            schedule=self.schedule,
            start_date=datetime.date(2026, 10, 30),
            end_date=datetime.date(2026, 11, 3),
        )
        with self.assertRaisesMessage(ValidationError, "before the schedule"):
            early.full_clean()

    def test_pauses_cannot_overlap(self) -> None:
        self.pause(16, 19).save()  # skips 16, 17, 18
        with self.assertRaisesMessage(ValidationError, "overlaps the one from Nov 16"):
            self.pause(18, 20).full_clean()
        self.pause(19, 20).full_clean()  # class resumes on 19, so no overlap

    def test_deleting_a_schedule_deletes_its_pauses(self) -> None:
        self.pause(16, 19).save()
        self.schedule.delete()
        self.assertEqual(SchedulePause.objects.count(), 0)


class ScheduleTodayTests(TestCase):
    """A class is released at 05:00 New York without daylight saving: 09:00 UTC."""

    def test_the_day_rolls_over_at_nine_utc_all_year(self) -> None:
        utc = datetime.UTC
        for month in (1, 7):  # winter and summer: no daylight-saving shift
            before = datetime.datetime(2026, month, 10, 8, 59, tzinfo=utc)
            at = datetime.datetime(2026, month, 10, 9, 0, tzinfo=utc)
            self.assertEqual(schedule_today(before), datetime.date(2026, month, 9))
            self.assertEqual(schedule_today(at), datetime.date(2026, month, 10))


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
                if (
                    path.name == "sources.json"
                ):  # the record of where the files came from
                    continue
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
    def test_each_feed_has_its_own_channel_description(self) -> None:
        tagline = "Word by word. Pasuk by pasuk. מאל״ף ועד תי״ו."
        closing = "Free, as always, at tanachstudy.com."
        programs = {
            "tanach-study": "An in-depth study of every pasuk in every sefer of "
            "Tanach, focused on the peshat of the text.",
            "parasha-study": "A study of the whole parasha each week, from the text "
            "up: its context, structure and themes.",
            "parasha-plus-study": "Fresh ideas on the weekly parasha, each track a "
            "different approach to the text.",
            "mishna-study": "A daily study of the Mishna, based on the commentary "
            "of the Rambam.",
        }
        itunes = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
        for slug, program in programs.items():
            with self.subTest(feed=slug):
                response = self.client.get(f"/feeds/podcast/{slug}")
                self.assertIn("charset=utf-8", response["Content-Type"])
                # Parsing the bytes checks the XML is well-formed UTF-8.
                channel = ElementTree.fromstring(response.content).find("channel")
                assert channel is not None
                expected = f"{tagline} {program} {closing}"
                self.assertEqual(channel.findtext("description"), expected)
                self.assertEqual(channel.findtext(f"{itunes}summary"), expected)
                # The Hebrew is sent as text, not character references.
                self.assertIn("מאל״ף ועד תי״ו".encode(), response.content)

    def test_the_plain_tanach_feeds_keep_their_description(self) -> None:
        for path in ("/feeds/rss/tanach-study", "/feeds/atom/tanach-study"):
            with self.subTest(feed=path):
                body = self.client.get(path).content.decode()
                self.assertNotIn("Pasuk by pasuk", body)
        rss = self.client.get("/feeds/rss/tanach-study").content.decode()
        self.assertIn("Tanach Study is an initiative", rss)

    def test_each_feed_points_at_its_cover_on_the_cdn(self) -> None:
        for slug in (
            "tanach-study",
            "mishna-study",
            "parasha-study",
            "parasha-plus-study",
        ):
            with self.subTest(feed=slug):
                body = self.client.get(f"/feeds/podcast/{slug}").content.decode()
                self.assertIn(
                    f'<itunes:image href="https://cdn.tanachstudy.com/assets/brand/v1/podcast/{slug}-cover.jpg"',
                    body,
                )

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
