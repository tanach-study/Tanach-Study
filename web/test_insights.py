"""Spec 60 (Track E 02): anonymous play counts and the staff insights page.
Off until D-36 (STATS_BEACON_ENABLED) and INSIGHTS_DASHBOARD_ENABLED."""

import datetime
import json
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from tssite.media.api import DailyStat, count_event
from tssite.progress.api import mark_learned
from tssite.testing import make_learner, make_recording

BROWSER = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1"


def clock(moment: datetime.datetime) -> "mock._patch[mock.MagicMock]":
    return mock.patch("web.views.stats._now", return_value=moment)


@override_settings(STATS_BEACON_ENABLED=True)
class BeaconTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.recording = make_recording(
            section="shofetim", section_title="Shoftim", unit="6"
        )
        self.moment = datetime.datetime(2026, 12, 8, 15, tzinfo=datetime.UTC)

    def beacon(self, event: str = "play", agent: str = BROWSER, **extra: object) -> int:
        body = {"recording_id": self.recording.id, "event": event, **extra}
        with clock(self.moment):
            response = self.client.post(
                "/stats/play/",
                json.dumps(body),
                content_type="application/json",
                HTTP_USER_AGENT=agent,
            )
        if response.status_code != 404:
            self.assertIn("no-store", response["Cache-Control"])
        return response.status_code

    def test_off_is_a_404(self) -> None:
        with override_settings(STATS_BEACON_ENABLED=False):
            self.assertEqual(self.beacon(), 404)
        self.assertFalse(DailyStat.objects.exists())

    def test_beacons_increment_the_right_row(self) -> None:
        self.assertEqual(self.beacon(), 204)
        self.assertEqual(self.beacon("complete", seconds=1500), 204)
        row = DailyStat.objects.get()
        self.assertEqual(row.recording_id, self.recording.id)
        self.assertEqual(row.day, datetime.date(2026, 12, 8))
        self.assertEqual((row.plays, row.completions, row.minutes), (1, 1, 25))

    def test_repeats_within_30_seconds_count_once(self) -> None:
        for _ in range(3):
            self.beacon()
        self.assertEqual(DailyStat.objects.get().plays, 1)
        # Another listener (another browser) counts
        self.beacon(agent=BROWSER + " other")
        self.assertEqual(DailyStat.objects.get().plays, 2)
        # The same listener after 30 seconds counts again
        cache.clear()
        self.beacon()
        self.assertEqual(DailyStat.objects.get().plays, 3)

    def test_bots_and_bad_bodies_are_dropped(self) -> None:
        self.beacon(agent="Googlebot/2.1 (+http://www.google.com/bot.html)")
        self.beacon(agent="")
        self.assertFalse(DailyStat.objects.exists())
        with clock(self.moment):
            response = self.client.post(
                "/stats/play/",
                "nope",
                content_type="application/json",
                HTTP_USER_AGENT=BROWSER,
            )
        self.assertEqual(response.status_code, 400)

    def test_the_day_is_new_yorks(self) -> None:
        # 03:00 UTC on the 9th is still the 8th in New York
        count_event(
            self.recording.id,
            "play",
            datetime.datetime(2026, 12, 9, 3, tzinfo=datetime.UTC),
        )
        self.assertEqual(DailyStat.objects.get().day, datetime.date(2026, 12, 8))

    def test_no_personal_data_in_the_table(self) -> None:
        names = {field.name for field in DailyStat._meta.get_fields()}  # noqa: SLF001  (the schema review)
        self.assertEqual(
            names, {"id", "day", "recording", "plays", "completions", "minutes"}
        )

    def test_pages_load_the_beacon_only_when_on(self) -> None:
        page = self.client.get("/tanach-study/perakim/shofetim/6/")
        self.assertContains(page, "stats-beacon.js")
        with override_settings(STATS_BEACON_ENABLED=False):
            page = self.client.get("/tanach-study/perakim/shofetim/6/")
        self.assertNotContains(page, "stats-beacon.js")


@override_settings(INSIGHTS_DASHBOARD_ENABLED=True)
class DashboardTests(TestCase):
    def setUp(self) -> None:
        self.shoftim = make_recording(
            section="shofetim", section_title="Shoftim", unit="6"
        )
        self.ruth = make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="1"
        )
        day = datetime.date(2026, 12, 8)
        DailyStat.objects.create(
            day=day, recording=self.shoftim, plays=1240, completions=300, minutes=9000
        )
        DailyStat.objects.create(
            day=day - datetime.timedelta(days=1),
            recording=self.ruth,
            plays=40,
            completions=10,
            minutes=200,
        )
        # Outside the 30 days: not counted
        DailyStat.objects.create(
            day=day - datetime.timedelta(days=60), recording=self.ruth, plays=999
        )
        learner = make_learner()
        mark_learned(
            learner,
            self.ruth.id,
            day,
            datetime.datetime(2026, 12, 8, 12, tzinfo=datetime.UTC),
        )
        self.staff = User.objects.create_user("jesse", is_staff=True)
        self.moment = datetime.datetime(2026, 12, 8, 18, tzinfo=datetime.UTC)

    def test_staff_only_and_never_cached(self) -> None:
        response = self.client.get("/admin/insights/")
        self.assertEqual(response.status_code, 302)
        self.client.force_login(make_learner("noa"))
        self.assertEqual(self.client.get("/admin/insights/").status_code, 302)
        self.client.force_login(self.staff)
        with clock(self.moment):
            response = self.client.get("/admin/insights/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-cache", response["Cache-Control"])

    def test_off_is_a_404(self) -> None:
        self.client.force_login(self.staff)
        with override_settings(INSIGHTS_DASHBOARD_ENABLED=False):
            self.assertEqual(self.client.get("/admin/insights/").status_code, 404)

    def test_totals_match_the_fixture(self) -> None:
        self.client.force_login(self.staff)
        with clock(self.moment):
            response = self.client.get("/admin/insights/")
        context = response.context
        self.assertEqual(context["plays"], 1280)
        self.assertEqual(context["completions"], 310)
        self.assertEqual(context["minutes"], 9200)
        self.assertEqual(context["marked_learned"], 1)
        self.assertEqual(context["active_learners"], 1)
        self.assertEqual(context["perakim"][0]["perek"], "6")
        self.assertEqual(context["perakim"][0]["plays"], 1240)
        self.assertContains(response, "שופטים ו׳")
        self.assertContains(response, "<rect", count=30)

    def test_csv_for_sponsors(self) -> None:
        self.client.force_login(self.staff)
        with clock(self.moment):
            response = self.client.get("/admin/insights/?format=csv")
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        body = response.content.decode()
        self.assertIn("Plays,1280", body)
        self.assertIn("Shoftim,6,שופטים ו׳,1240,300", body)
