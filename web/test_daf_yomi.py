"""Today's Daf Yomi on the home page's Today block, the Daf landing and My Learning."""

import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from tssite.core.files import cdn_url
from tssite.people.api import Teacher
from tssite.testing import make_recording
from web.views import home_today
from web.views import today as today_view

from .test_accounts import GOOGLE_ON

DAY = datetime.date(2026, 12, 30)  # Temurah 10 (תמורה י׳)
# Noon in New York (UTC-4 here)
NOON = datetime.datetime(2026, 12, 30, 16, tzinfo=datetime.UTC)
PAGE = "/talmud-study/dapim/kadashim/temura/10/"
SEFARIA = "https://www.sefaria.org/Temurah.10a?lang=bi"


@override_settings(**GOOGLE_ON, ACCOUNTS_HOST="", DAILY_TANACH_START=DAY)
class DafYomiTests(TestCase):
    def _record(self) -> None:
        other = Teacher.objects.create(
            title="R.", fname="David", lname="Other", short_bio="", long_bio=""
        )
        salem = Teacher.objects.create(
            title="R.", fname="Joseph", lname="Salem", short_bio="", long_bio=""
        )
        for teacher in (other, salem):
            make_recording(
                division="talmud",
                segment="kadashim",
                section="temura",
                section_title="Temurah",
                unit="10",
                teacher=teacher,
                audio="a.mp3",
            )

    def _public(self, path: str) -> str:
        with mock.patch.object(home_today, "_now", return_value=NOON):
            response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def _my_learning(self) -> str:
        user = get_user_model().objects.create_user("dina", password="x")
        self.client.force_login(user)
        with mock.patch.object(today_view, "_now", return_value=NOON):
            response = self.client.get("/accounts/today/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_home_today_block_names_the_daf_and_salem(self) -> None:
        self._record()
        html = self._public("/")
        self.assertIn(f'Daf Yomi: <a href="{PAGE}">Temurah 10</a>', html)
        self.assertIn("תמורה י׳", html)
        self.assertIn("R. Joseph Salem", html)

    def test_daf_landing_starts_with_todays_daf(self) -> None:
        self._record()
        html = self._public("/talmud-study/")
        self.assertIn("Today&#x27;s daf", html)
        self.assertIn(f'<a href="{PAGE}">Temurah 10 with R. Joseph Salem</a>', html)
        self.assertIn(f'class="button" href="{PAGE}">Start', html)

    def test_daf_page_plays_salem_first(self) -> None:
        self._record()
        with mock.patch(
            "web.views.talmud.file_url", side_effect=lambda f: cdn_url(str(f))
        ):
            html = self._public(PAGE)
        self.assertLess(html.index("Salem"), html.index("Other"))

    def test_my_learning_shows_todays_daf(self) -> None:
        self._record()
        html = self._my_learning()
        self.assertIn("Today's daf", html)
        self.assertIn(f'<a href="{PAGE}">Temurah 10</a>', html)
        self.assertIn("with R. Joseph Salem", html)

    def test_a_daf_without_a_class_goes_to_sefaria(self) -> None:
        html = self._public("/talmud-study/")
        self.assertIn(f'<a href="{SEFARIA}">Temurah 10: read it on Sefaria</a>', html)
        self.assertIn(SEFARIA, self._public("/"))
        self.assertIn("It has no class on the site yet", self._my_learning())
