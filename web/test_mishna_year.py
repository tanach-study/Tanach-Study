import datetime
from contextlib import AbstractContextManager
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from tssite.schedules.api import MishnaYear
from web.views import mishna_year as mishna_year_view

from .test_accounts import GOOGLE_ON
from .test_today import START as DAILY_START
from .test_today import clock

TODAY = datetime.date(2027, 1, 4)  # a Monday


def on_day(day: datetime.date) -> AbstractContextManager[object]:
    return mock.patch.object(mishna_year_view, "schedule_today", return_value=day)


@override_settings(**GOOGLE_ON, ACCOUNTS_HOST="", DAILY_TANACH_START=DAILY_START)
class MishnaYearPageTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("dina", password="x")

    def test_needs_a_sign_in(self) -> None:
        response = self.client.get("/accounts/mishna-year/")
        self.assertEqual(response.status_code, 302)

    def test_preview_shows_the_amount_and_the_end_without_saving(self) -> None:
        self.client.force_login(self.user)
        with on_day(TODAY):
            response = self.client.post(
                "/accounts/mishna-year/",
                {
                    "start": "2027-01-03",
                    "pace": "year",
                    "pause": "on",
                    "action": "preview",
                },
            )
        self.assertContains(response, "14 mishnayot a day; you finish on")
        self.assertFalse(MishnaYear.objects.exists())
        with on_day(TODAY):
            own = self.client.post(
                "/accounts/mishna-year/",
                {
                    "start": "2027-01-03",
                    "pace": "own",
                    "per_day": "20",
                    "action": "preview",
                },
            )
        self.assertContains(
            own, "20 mishnayot a day; you finish on Saturday, July 31, 2027."
        )

    def test_start_shows_todays_mishnayot_on_my_learning(self) -> None:
        self.client.force_login(self.user)
        with on_day(TODAY):
            response = self.client.post(
                "/accounts/mishna-year/",
                {
                    "start": "2027-01-03",
                    "pace": "own",
                    "per_day": "10",
                    "pause": "on",
                    "calendar": "diaspora",
                    "action": "save",
                },
            )
        self.assertRedirects(
            response, "/accounts/today/", fetch_redirect_response=False
        )
        plan = MishnaYear.objects.get(user=self.user)
        self.assertEqual(plan.per_day, 10)
        self.assertIn("shabbat", plan.skip_days)
        with clock(TODAY):
            today = self.client.get("/accounts/today/")
        self.assertContains(today, "Berachot 2:6–8")
        self.assertContains(today, 'href="/mishna-study/perek/zeraim/berachot/3/"')
        # and Shabbat says so
        with clock(datetime.date(2027, 1, 9)):
            shabbat = self.client.get("/accounts/today/")
        self.assertContains(shabbat, "No mishnayot today")

    def test_my_learning_offers_to_start(self) -> None:
        self.client.force_login(self.user)
        with clock(TODAY):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "Start Mishna in a year")

    def test_a_bad_amount_is_refused(self) -> None:
        self.client.force_login(self.user)
        with on_day(TODAY):
            response = self.client.post(
                "/accounts/mishna-year/",
                {
                    "start": "2027-01-03",
                    "pace": "own",
                    "per_day": "0",
                    "action": "save",
                },
            )
        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response, "Choose 1 to 60 mishnayot a day.", status_code=400
        )
        self.assertFalse(MishnaYear.objects.exists())

    def test_stop_deletes_the_plan_and_others_are_untouched(self) -> None:
        other = get_user_model().objects.create_user("levi", password="x")
        MishnaYear.objects.create(user=other, start_date=TODAY)
        MishnaYear.objects.create(user=self.user, start_date=TODAY)
        self.client.force_login(self.user)
        with on_day(TODAY):
            page = self.client.get("/accounts/mishna-year/")
            self.assertContains(page, "Your plan")
            self.assertContains(page, "no-store", count=0)
            self.assertIn("no-store", page["Cache-Control"])
            self.client.post("/accounts/mishna-year/", {"action": "stop"})
        self.assertEqual(
            list(MishnaYear.objects.values_list("user__username", flat=True)), ["levi"]
        )
