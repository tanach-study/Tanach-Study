"""The daily parasha pages: today's part, the week, and the two calendars."""

import datetime
from unittest import mock

from django.test import TestCase, override_settings

from tssite.people.api import Teacher
from tssite.testing import make_recording

D = datetime.date


def record_miketz(
    parts: range = range(1, 7), series: str = "first", teacher: Teacher | None = None
) -> None:
    for part in parts:
        make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="miketz",
            unit_title="Miketz",
            part=str(part),
            series=series,
            teacher=teacher,
            audio=f"archives/Torah/Bereshit/miketz-{part}-{series}.mp3",
        )


# Audio URLs come from the file storage, which is S3 in production and needs a
# bucket; the tests only need a name to link to.
LOCAL_FILES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}


@override_settings(STORAGES=LOCAL_FILES)
class DailyParashaPageTests(TestCase):
    def page(self, day: D, query: str = "") -> str:
        with mock.patch("web.views.daily_parasha.today_in", return_value=day):
            response = self.client.get("/parasha-study/daily/" + query)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def get(self, day: D, calendar: str = "diaspora") -> str:
        """What one calendar shows (both are in the page)."""
        html = self.page(day)
        start = html.index(f'data-calendar-panel="{calendar}"')
        end = html.find("data-calendar-panel=", start + 1)
        return html[start : end if end != -1 else html.index("</main>")]

    def test_today_is_part_k_of_this_weeks_parasha(self) -> None:
        record_miketz()
        html = self.get(D(2026, 12, 9))  # Wednesday: part 4
        self.assertIn("Parashat Miketz", html)
        self.assertIn("Miketz, part 4", html)
        self.assertIn("miketz-4-first.mp3", html)
        self.assertNotIn("miketz-3-first.mp3", html)
        self.assertIn("/parasha-study/perakim/bereshit/miketz/?part=4", html)

    def test_the_week_lists_sunday_to_shabbat_with_today_marked(self) -> None:
        record_miketz()
        html = self.get(D(2026, 12, 9))
        for text in ("Sunday", "Friday", "Shabbat", "Miketz part 1", "Miketz part 6"):
            self.assertIn(text, html)
        self.assertIn("Review", html)
        self.assertEqual(html.count('aria-current="date"'), 1)
        self.assertIn('class="learn now"', html)

    def test_shabbat_is_a_review_of_all_six_parts(self) -> None:
        record_miketz()
        html = self.get(D(2026, 12, 12))
        self.assertIn("Shabbat: review Parashat Miketz", html)
        for k in range(1, 7):
            self.assertIn(f"Miketz, part {k}</a>", html)
        self.assertIn("Next class: Dec 13", html)
        self.assertNotIn("<audio controls", html)

    def test_a_part_without_a_recording_shows_the_aliyot(self) -> None:
        record_miketz(parts=range(1, 4))  # parts 4 to 6 are not recorded
        html = self.get(D(2026, 12, 9))
        self.assertIn("No recording of this part yet.", html)
        self.assertIn("Read the aliyot: Bereshit 42:19-43:15", html)
        self.assertNotIn("<audio controls", html)
        self.assertNotIn("Open part 4", html)  # no page to open for it

    def test_a_second_series_or_teacher_does_not_add_a_day(self) -> None:
        teacher = Teacher.objects.create(
            title="Rabbi", fname="Dan", lname="Levi", short_bio="", long_bio=""
        )
        record_miketz()
        record_miketz(series="second", teacher=teacher)
        html = self.get(D(2026, 12, 9))
        self.assertEqual(html.count("Miketz, part 4"), 1)
        self.assertEqual(html.count("<audio controls"), 1)
        self.assertIn("miketz-4-first.mp3", html)
        self.assertNotIn("second.mp3", html)

    def test_a_double_parasha_has_two_parts_today(self) -> None:
        for slug, title in (("aharei-mot", "Acharei Mot"), ("kedoshim", "Kedoshim")):
            make_recording(
                division="torah",
                section="vayikra",
                section_title="Vayikra",
                unit=slug,
                unit_title=title,
                part="4",
                audio=f"archives/Torah/Vayikra/{slug}-4.mp3",
            )
        html = self.get(D(2026, 4, 22))
        self.assertIn("Double parasha: two parts today.", html)
        self.assertIn("Aharei Mot, part 4", html)
        self.assertIn("Kedoshim, part 4", html)
        self.assertEqual(html.count("<audio controls"), 2)

    def test_a_holiday_week_rests(self) -> None:
        html = self.get(D(2026, 9, 8))
        self.assertIn("Rosh HaShanah", html)
        self.assertNotIn("This week</h2>", html)  # no list of days in a holiday week
        self.assertNotIn("<table", html)
        self.assertIn("No weekly parasha this Shabbat", html)
        self.assertIn("Next class: Sep 14", html)
        self.assertNotIn("<audio controls", html)

    def test_the_two_calendars_differ_on_the_eighth_day_of_pesach(self) -> None:
        make_recording(
            division="torah",
            section="vayikra",
            section_title="Vayikra",
            unit="shemini",
            unit_title="Shemini",
            part="5",
            audio="archives/Torah/Vayikra/shemini-5.mp3",
        )
        outside = self.get(D(2026, 4, 9))
        israel = self.get(D(2026, 4, 9), "israel")
        self.assertIn("Catch up on Shabbat.", outside)
        self.assertNotIn("<audio controls", outside)
        self.assertIn("Shemini, part 5", israel)
        self.assertIn("shemini-5.mp3", israel)

    def test_a_class_is_released_at_0500_utc_minus_4_all_year(self) -> None:
        from web.views import daily_parasha

        def day(month: int, d: int, hour: int, minute: int) -> D:
            moment = datetime.datetime(
                2026, month, d, hour, minute, tzinfo=datetime.UTC
            )
            return daily_parasha.today_in("diaspora", now=moment)

        # 09:00 UTC is 05:00 at UTC-4, in winter and in summer alike
        self.assertEqual(day(12, 10, 8, 59), D(2026, 12, 9))
        self.assertEqual(day(12, 10, 9, 0), D(2026, 12, 10))
        self.assertEqual(day(7, 10, 8, 59), D(2026, 7, 9))
        self.assertEqual(day(7, 10, 9, 0), D(2026, 7, 10))
        # the calendar does not move the day
        moment = datetime.datetime(2026, 12, 10, 9, 0, tzinfo=datetime.UTC)
        self.assertEqual(daily_parasha.today_in("israel", now=moment), D(2026, 12, 10))

    def test_beyond_the_calendar_it_says_so(self) -> None:
        html = self.get(D(2040, 1, 1))
        self.assertIn("The calendar ends here", html)

    def test_no_attribution_on_the_page(self) -> None:
        html = self.page(D(2026, 12, 9))
        self.assertNotIn("Hebcal", html)
        self.assertNotIn("six parts again", html)

    def test_the_switch_is_a_radio_group_with_the_calendar_in_the_query(self) -> None:
        for query, checked, shown in (
            ("", "diaspora", "diaspora"),
            ("?calendar=diaspora", "diaspora", "diaspora"),
            ("?calendar=israel", "israel", "israel"),
            ("?calendar=nonsense", "diaspora", "diaspora"),  # no redirect
        ):
            html = self.page(D(2026, 12, 9), query)
            with self.subTest(query=query):
                self.assertIn("Diaspora</span>", html)
                self.assertIn("Israel</span>", html)
                self.assertIn(f'value="{checked}" checked', html)
                self.assertEqual(html.count(" checked"), 1)
                other = "israel" if shown == "diaspora" else "diaspora"
                self.assertIn(f'data-calendar-panel="{other}" hidden', html)
                self.assertNotIn(f'data-calendar-panel="{shown}" hidden', html)
                # a form that works without JavaScript
                self.assertIn('method="get"', html)
                self.assertIn("<noscript>", html)

    def test_both_calendars_are_in_the_page_and_nothing_is_stored(self) -> None:
        record_miketz()
        with mock.patch(
            "web.views.daily_parasha.today_in", return_value=D(2026, 12, 9)
        ):
            response = self.client.get("/parasha-study/daily/?calendar=israel")
        html = response.content.decode()
        self.assertEqual(html.count("Miketz, part 4"), 2)
        self.assertNotIn("Set-Cookie", response)
        self.assertNotIn("Vary", response)
        self.assertNotIn("localStorage", html)
        self.assertContains(response, "daily-parasha.js")

    def test_the_old_israel_address_goes_to_the_query(self) -> None:
        self.assertRedirects(
            self.client.get("/parasha-study/daily/israel/"),
            "/parasha-study/daily/?calendar=israel",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_cached_like_the_other_database_pages(self) -> None:
        response = self.client.get("/parasha-study/daily/")
        self.assertIn("s-maxage=300", response["Cache-Control"])
        self.assertNotIn("Set-Cookie", response)

    def test_the_parasha_study_page_links_to_it(self) -> None:
        response = self.client.get("/parasha-study/")
        self.assertContains(response, 'href="/parasha-study/daily/"')

    def test_slashless_url_redirects(self) -> None:
        self.assertRedirects(
            self.client.get("/parasha-study/daily"),
            "/parasha-study/daily/",
            status_code=301,
            fetch_redirect_response=False,
        )
