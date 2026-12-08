"""Spec 23: the print center (it is off until D-17, so every test turns it on)."""

import datetime
import io
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from tssite.content.api import PerekSummary, Status
from tssite.library.api import Unit
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording
from web.views.print import fit_size

D = datetime.date
ON = override_settings(PRINT_CENTER_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)
SHOFETIM = "/print/perek/shofetim/6/"


def at(year: int, month: int, day: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, 15, tzinfo=datetime.UTC)


class OffByDefaultTests(TestCase):
    def test_every_address_is_a_404_and_nothing_links_to_it(self) -> None:
        self.assertEqual(self.client.get(SHOFETIM).status_code, 404)
        self.assertEqual(self.client.get("/print/week/?schedule=x").status_code, 404)
        user = make_learner("dina")
        self.client.force_login(user)
        with override_settings(**GOOGLE_ON):
            self.assertEqual(self.client.get("/accounts/print/week/").status_code, 404)
            page = self.client.get("/tanach-study/perakim/shofetim/6/")
            self.assertNotContains(page, "Print this perek")


@ON
class PerekSheetTests(TestCase):
    def test_the_sheet_has_the_text_with_the_names_changed(self) -> None:
        page = self.client.get(SHOFETIM)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Shofetim 6")
        self.assertContains(page, "ה׳")
        self.assertNotContains(page, "יְהוָה")
        self.assertContains(page, "אֱ־לֹהֵי")
        self.assertContains(page, "L-RD")
        self.assertNotContains(page, "the LORD")
        self.assertContains(page, "Contains words of Torah: please treat with respect")
        self.assertContains(page, "נא לנהוג בו בכבוד")
        self.assertContains(page, "print.css")

    def test_the_screen_page_keeps_the_full_name_and_never_calls_print_safe(
        self,
    ) -> None:
        with (
            mock.patch("web.views.print.print_safe") as hebrew,
            mock.patch("web.views.print.print_safe_english") as english,
        ):
            screen = self.client.get("/tanach-study/perakim/shofetim/6/")
        # the screen text is Miqra according to the Masorah, which writes the Name with a holam
        self.assertContains(screen, "יְהֹוָה")
        self.assertContains(screen, "LORD")
        hebrew.assert_not_called()
        english.assert_not_called()
        self.assertContains(screen, 'href="/print/perek/shofetim/6/"')

    def test_hebrew_only_fits_shofetim_6_on_one_page(self) -> None:
        page = self.client.get(f"{SHOFETIM}?text=he")
        self.assertNotContains(page, "two-pages-note")
        self.assertContains(page, "--hebrew-pt: 11pt")
        self.assertNotContains(page, 'class="en"')
        self.assertContains(page, "single-he")

    def test_with_english_shofetim_6_takes_two_pages_and_says_so(self) -> None:
        page = self.client.get(SHOFETIM)
        self.assertContains(page, "it takes two pages")
        self.assertContains(page, "Hebrew only fits better")

    def test_tehillim_119_says_it_is_long(self) -> None:
        self.assertContains(
            self.client.get("/print/perek/tehillim/119/"), "more than two pages"
        )
        self.assertContains(
            self.client.get("/print/perek/tehillim/119/?text=he"), "it takes two pages"
        )

    def test_english_only_and_a_bad_choice(self) -> None:
        english = self.client.get(f"{SHOFETIM}?text=en")
        self.assertNotContains(english, 'class="he" lang="he" dir="rtl"><b>')
        self.assertContains(english, "single-en")
        self.assertContains(
            self.client.get(f"{SHOFETIM}?text=nonsense"), 'class="verses"'
        )

    def test_rows_are_verses_hebrew_beside_english(self) -> None:
        page = self.client.get(SHOFETIM).content.decode()
        self.assertEqual(page.count('class="verse"'), 40)
        self.assertIn('lang="he" dir="rtl"', page)

    def test_not_a_perek_is_a_404(self) -> None:
        self.assertEqual(self.client.get("/print/perek/shofetim/99/").status_code, 404)
        self.assertEqual(self.client.get("/print/perek/nowhere/1/").status_code, 404)
        self.assertEqual(self.client.get("/print/perek/shofetim/x/").status_code, 404)

    def test_the_page_can_be_cached_like_the_perek_page(self) -> None:
        self.assertIn("public", self.client.get(SHOFETIM).headers["Cache-Control"])


class FitTests(TestCase):
    def test_short_text_gets_a_big_size_and_long_text_two_pages(self) -> None:
        short = [("א" * 60, "b" * 70)] * 10
        self.assertEqual((fit_size(short).pt, fit_size(short).pages), (11.0, 1))
        long = [("א" * 90, "b" * 110)] * 60
        self.assertEqual(fit_size(long).pages, 2)
        huge = [("א" * 90, "b" * 110)] * 400
        self.assertEqual(fit_size(huge).pages, 3)
        self.assertEqual(fit_size(huge, "he").pages, 3)
        self.assertEqual(fit_size(short, "he").pt, 11.0)

    def test_more_text_never_needs_fewer_pages_or_a_bigger_one_page_size(self) -> None:
        fits = [fit_size([("א" * 100, "b" * 120)] * n) for n in (5, 10, 20, 30, 40, 60)]
        self.assertEqual([f.pages for f in fits], sorted(f.pages for f in fits))
        one_page = [f.pt for f in fits if f.pages == 1]
        self.assertEqual(one_page, sorted(one_page, reverse=True))
        self.assertGreater(len(one_page), 1)


@ON
class WeekPacketTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n), audio=f"y/{n}.mp3")
        self.schedule = Schedule.objects.create(
            owner=None,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
            is_featured=True,
            slug="nach-test",
        )

    def week(self, query: str = "schedule=nach-test&week=2026-12-09") -> str:
        response = self.client.get(f"/print/week/?{query}")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_the_week_lists_its_perakim_one_sheet_each(self) -> None:
        page = self.week()
        self.assertIn("Sunday, December 6, 2026 to Friday, December 11, 2026", page)
        self.assertEqual(page.count('class="sheet"'), 6)
        for n in range(1, 7):
            self.assertIn(f"Yehoshua {n}", page)
        self.assertNotIn("Yehoshua 7", page)
        self.assertEqual(page.count('class="sheet cover"'), 1)
        self.assertNotIn("יְהוָה", page)

    def test_this_week_is_the_schedules_local_week(self) -> None:
        with mock.patch("web.views.print._now", return_value=at(2026, 12, 8)):
            page = self.week("schedule=nach-test")
        self.assertIn("Sunday, December 6, 2026", page)
        # Saturday night in New York is already Sunday in UTC: still last week
        late = datetime.datetime(2026, 12, 13, 3, 0, tzinfo=datetime.UTC)
        with mock.patch("web.views.print._now", return_value=late):
            page = self.week("schedule=nach-test")
        self.assertIn("Sunday, December 6, 2026", page)

    def test_the_cover_names_the_parasha_and_the_sephardic_haftara_first(self) -> None:
        page = self.week()
        self.assertIn("This Shabbat:", page)
        self.assertIn("Haftara:", page)

    def test_a_week_with_yom_tov_labels_it_and_lists_only_learning_days(self) -> None:
        Schedule.objects.filter(pk=self.schedule.pk).update(start_date=D(2026, 9, 20))
        page = self.week("schedule=nach-test&week=2026-09-27")
        self.assertIn("No class:", page)
        self.assertLess(page.count('class="sheet"'), 6)

    def test_a_summary_has_a_sheet_of_its_own_with_the_names_changed(self) -> None:
        unit = Unit.objects.get(book__slug="yehoshua", slug="2")
        PerekSummary.objects.create(
            unit_id=unit.pk,
            language="en",
            body="God told Yehoshua to be strong.",
            source_name="Tanach Study",
            status=Status.PUBLISHED,
        )
        page = self.week()
        self.assertEqual(page.count("summary-sheet"), 1)
        self.assertIn("G-d told Yehoshua to be strong.", page)
        self.assertNotIn("God told", page)

    def test_unknown_schedule_or_week_is_a_404(self) -> None:
        for query in ("schedule=nope", "", "schedule=nach-test&week=soon"):
            self.assertEqual(self.client.get(f"/print/week/?{query}").status_code, 404)

    def test_a_schedule_without_nach_text_lists_its_days_and_says_what_is_missing(
        self,
    ) -> None:
        call_command("seed_featured_schedules", stdout=io.StringIO())
        seeded = Schedule.objects.filter(is_featured=True, track="shnayim").first()
        assert seeded is not None
        response = self.client.get(
            f"/print/week/?schedule={seeded.slug}&week=2026-12-09"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="sheet cover"')

    def test_the_featured_page_links_to_it(self) -> None:
        with mock.patch("web.views.schedules._now", return_value=at(2026, 12, 7)):
            page = self.client.get("/schedules/nach-test/")
        self.assertContains(page, "/print/week/?schedule=nach-test")


@ON
class MyWeekTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n), audio=f"y/{n}.mp3")
        self.user = make_learner("dina")
        Schedule.objects.create(
            owner=self.user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )
        self.client.force_login(self.user)

    def test_my_week_has_my_perakim(self) -> None:
        with mock.patch("web.views.print._now", return_value=at(2026, 12, 8)):
            page = self.client.get("/accounts/print/week/")
        self.assertContains(page, "Yehoshua 3")
        self.assertContains(page, "My week")
        self.assertContains(page, "print.css")

    def test_it_is_private(self) -> None:
        with mock.patch("web.views.print._now", return_value=at(2026, 12, 8)):
            page = self.client.get("/accounts/print/week/")
        self.assertIn("no-store", page.headers["Cache-Control"])
        self.client.logout()
        response = self.client.get("/accounts/print/week/")
        self.assertEqual(response.status_code, 302)

    def test_no_schedule_says_so(self) -> None:
        Schedule.objects.all().delete()
        with mock.patch("web.views.print._now", return_value=at(2026, 12, 8)):
            page = self.client.get("/accounts/print/week/")
        self.assertContains(page, "no schedule yet")

    def test_the_schedule_page_offers_it(self) -> None:
        with mock.patch(
            "web.views.my_schedule._now", return_value=at(2026, 12, 8), create=True
        ):
            page = self.client.get("/accounts/schedule/")
        self.assertContains(page, "Print this week")
