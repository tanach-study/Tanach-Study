"""A learner's own schedule: recordings in their order, at their pace."""

import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from tssite.schedules.api import Schedule, ScheduleItem
from tssite.testing import make_recording
from web.views import my_schedules

from .test_accounts import GOOGLE_ON
from .test_today import clock

START = datetime.date(2026, 12, 6)  # a Sunday


@override_settings(**GOOGLE_ON, ACCOUNTS_HOST="", DAILY_TANACH_START=START)
class MySchedulesTests(TestCase):
    def setUp(self) -> None:
        User = get_user_model()
        self.user = User.objects.create_user("dina", first_name="Dina", password="x")
        self.other = User.objects.create_user("eli", password="x")
        self.yehoshua = [make_recording(unit=str(n)) for n in range(1, 4)]
        self.shemot = make_recording(
            division="torah",
            section="shemot",
            section_title="Shemot",
            unit="1",
            part="2",
        )
        self.client.force_login(self.user)

    def _schedule(self, *recordings: int, **fields: object) -> Schedule:
        schedule = Schedule.objects.create(
            owner=self.user,
            name="Mine",
            start_date=START,
            **fields,
        )
        for position, recording in enumerate(recordings):
            ScheduleItem.objects.create(
                schedule=schedule, recording_id=recording, position=position
            )
        return schedule

    def _order(self, schedule: Schedule) -> list[int]:
        return list(
            ScheduleItem.objects.filter(schedule=schedule)
            .order_by("position")
            .values_list("recording_id", flat=True)
        )

    def test_walks_through_the_learners_order_skipping_shabbat(self) -> None:
        y1, y2, y3 = (r.id for r in self.yehoshua)
        schedule = self._schedule(self.shemot.id, y3, y1, y2)
        days = schedule.get_classes(until=START + datetime.timedelta(days=10))
        self.assertEqual(
            [(d, [c.id for c in classes]) for d, classes in days],
            [
                (START, [self.shemot.id]),
                (START + datetime.timedelta(days=1), [y3]),
                (START + datetime.timedelta(days=2), [y1]),
                (START + datetime.timedelta(days=3), [y2]),
            ],
        )
        # A Friday start: Shabbat is skipped
        friday = START + datetime.timedelta(days=5)
        schedule.start_date = friday
        days = schedule.get_classes(until=friday + datetime.timedelta(days=3))
        self.assertEqual(
            [d for d, _c in days],
            [
                friday,
                friday + datetime.timedelta(days=2),
                friday + datetime.timedelta(days=3),
            ],
        )

    def test_pace_and_every_day(self) -> None:
        y1, y2, y3 = (r.id for r in self.yehoshua)
        schedule = self._schedule(y1, y2, y3, pace=2, skip_days="")
        days = schedule.get_classes(until=START + datetime.timedelta(days=5))
        self.assertEqual([[c.id for c in cs] for _d, cs in days], [[y1, y2], [y3]])

    def test_public_pages_leave_out_owned_schedules(self) -> None:
        schedule = self._schedule(self.yehoshua[0].id)
        self.assertNotContains(self.client.get("/schedules/"), "Mine")
        self.assertEqual(self.client.get(f"/schedules/{schedule.id}/").status_code, 404)
        # the feed works by its address, like every schedule's
        with mock.patch("tssite.schedules.holidays.schedule_today", return_value=START):
            feed = self.client.get(f"/feeds/rss/schedule/{schedule.id}")
        self.assertEqual(feed.status_code, 200)

    def test_create_add_reorder_remove(self) -> None:
        response = self.client.post(
            "/accounts/schedules/",
            {
                "name": "Winter",
                "pace": "1",
                "start_date": START.isoformat(),
                "skip": "holidays",
                "calendar": "diaspora",
            },
        )
        schedule = Schedule.objects.get(owner=self.user)
        self.assertRedirects(
            response,
            f"/accounts/schedules/{schedule.id}/",
            fetch_redirect_response=False,
        )
        y1, y2, _y3 = (r.id for r in self.yehoshua)

        page = self.client.get(
            f"/accounts/schedules/add/?recording={y1}&recording={y2}"
        )
        self.assertContains(page, "Yehoshua 1")
        self.assertContains(page, "Winter")
        for recording in (y1, y2, self.shemot.id):
            self.client.post(
                f"/accounts/schedules/add/?recording={recording}",
                {"recording": str(recording), "schedule": str(schedule.id)},
            )
        self.assertEqual(self._order(schedule), [y1, y2, self.shemot.id])

        url = f"/accounts/schedules/{schedule.id}/"
        item = ScheduleItem.objects.get(schedule=schedule, recording_id=self.shemot.id)
        self.client.post(url, {"action": "up", "item": str(item.id)})
        self.assertEqual(self._order(schedule), [y1, self.shemot.id, y2])
        self.client.post(url, {"action": "up", "item": str(item.id)})
        self.client.post(url, {"action": "up", "item": str(item.id)})  # already first
        self.assertEqual(self._order(schedule), [self.shemot.id, y1, y2])
        first = ScheduleItem.objects.get(schedule=schedule, recording_id=y1)
        self.client.post(url, {"action": "down", "item": str(first.id)})
        self.assertEqual(self._order(schedule), [self.shemot.id, y2, y1])
        self.client.post(url, {"action": "remove", "item": str(first.id)})
        self.assertEqual(self._order(schedule), [self.shemot.id, y2])

        with mock.patch.object(my_schedules, "schedule_today", return_value=START):
            page = self.client.get(url)
        self.assertContains(page, "Shemot 1, part 2")
        self.assertContains(page, "Today, Sun Dec 6")
        self.assertContains(page, f"/feeds/rss/schedule/{schedule.id}")

    def test_settings_and_delete(self) -> None:
        schedule = self._schedule(self.yehoshua[0].id)
        url = f"/accounts/schedules/{schedule.id}/"
        self.client.post(
            url,
            {
                "action": "settings",
                "name": "Faster",
                "pace": "3",
                "start_date": "2027-01-03",
                "skip": "none",
                "calendar": "israel",
            },
        )
        schedule.refresh_from_db()
        self.assertEqual(
            (
                schedule.name,
                schedule.pace,
                schedule.start_date,
                schedule.skip_days,
                schedule.calendar,
            ),
            ("Faster", 3, datetime.date(2027, 1, 3), "", "israel"),
        )
        bad = self.client.post(url, {"action": "settings", "name": "", "pace": "1"})
        self.assertContains(bad, "Give the schedule a name.")
        self.client.post(url, {"action": "delete"})
        self.assertFalse(Schedule.objects.filter(id=schedule.id).exists())

    def test_only_the_owner_sees_or_changes_it(self) -> None:
        schedule = self._schedule(self.yehoshua[0].id)
        self.client.force_login(self.other)
        url = f"/accounts/schedules/{schedule.id}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"action": "delete"}).status_code, 404)
        self.client.post(
            f"/accounts/schedules/add/?recording={self.shemot.id}",
            {"recording": str(self.shemot.id), "schedule": str(schedule.id)},
        )
        self.assertEqual(self._order(schedule), [self.yehoshua[0].id])
        self.client.logout()
        self.assertEqual(self.client.get("/accounts/schedules/").status_code, 302)

    def test_add_to_a_new_schedule(self) -> None:
        self.client.post(
            f"/accounts/schedules/add/?recording={self.shemot.id}",
            {"recording": str(self.shemot.id), "schedule": "new", "name": "Torah"},
        )
        schedule = Schedule.objects.get(owner=self.user)
        self.assertEqual(schedule.name, "Torah")
        self.assertEqual(self._order(schedule), [self.shemot.id])

    def test_today_shows_todays_class(self) -> None:
        self._schedule(self.yehoshua[2].id, self.yehoshua[0].id)
        with clock(START + datetime.timedelta(days=1)):
            html = self.client.get("/accounts/today/").content.decode()
        self.assertIn(">Mine</a>", html)
        self.assertIn("Yehoshua 1", html)
        self.assertIn('href="/accounts/schedules/">My schedules', html)

    def test_perek_page_links_to_add(self) -> None:
        html = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        self.assertIn(
            f'href="/accounts/schedules/add/?recording={self.yehoshua[0].id}"', html
        )

    def test_library_links_to_add(self) -> None:
        html = self.client.get("/library/").content.decode()
        self.assertIn(
            f'href="/accounts/schedules/add/?recording={self.shemot.id}"', html
        )
