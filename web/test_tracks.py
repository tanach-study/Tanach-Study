"""Spec 13: every program as a track, and featured schedules anyone can follow."""

import datetime
import io
import json
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

import web.snapshot_schedules as snapshot
from tssite.progress.api import LearnerSettings
from tssite.schedules.api import (
    PROGRAMS,
    DayKind,
    DayPlan,
    Schedule,
    ScheduleFollow,
    Track,
    get_track,
    learning_dates,
    register,
    schedule_day,
    unregister,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date


def at(
    year: int, month: int, day: int, hour: int = 12
) -> list["mock._patch[mock.MagicMock]"]:
    moment = datetime.datetime(year, month, day, hour, tzinfo=datetime.UTC)
    return [
        mock.patch("web.views.today._now", return_value=moment),
        mock.patch("web.views.schedules._now", return_value=moment),
    ]


class Clock:
    def __init__(self, *args: int) -> None:
        self.patches = at(*args)

    def __enter__(self) -> None:
        for p in self.patches:
            p.start()

    def __exit__(self, *exc: object) -> None:
        for p in self.patches:
            p.stop()


class ProgramTests(TestCase):
    def test_eight_programs_with_their_colours_and_hebrew_names(self) -> None:
        self.assertEqual(
            [(p.name, p.hebrew, p.colour) for p in PROGRAMS],
            [
                ("Tanach", "תנ״ך", "#00748D"),
                ("One sefer", "ספר", "#2E6DB4"),
                ("Tehillim", "תהילים", "#6B3A8C"),
                ("Parasha", "פרשה", "#2E6B4F"),
                ("Parasha Plus", "פרשה פלוס", "#2E6B4F"),
                ("Mishna", "משנה", "#A4343A"),
                ("Talmud", "תלמוד", "#B8741A"),
                ("Emunah", "אמונה", "#C9554F"),
            ],
        )
        self.assertFalse(any("Study" in p.name for p in PROGRAMS))

    def test_new_tracks(self) -> None:
        shnayim = get_track("shnayim")
        assert shnayim is not None
        self.assertEqual((shnayim.default_per_day, shnayim.personal), (2, False))
        emunah = get_track("emunah")
        assert emunah is not None
        self.assertEqual(emunah.colour, "#C9554F")

    def test_parasha_plus_tracks_come_from_the_catalog(self) -> None:
        make_recording(
            division="parasha", segment="rashi", section="bereshit", unit="1"
        )
        track = get_track("parasha-plus:rashi")
        assert track is not None
        self.assertEqual(track.name, "Parasha Plus: Rashi")
        self.assertEqual(len(track.units()), 1)
        self.assertIsNone(get_track("parasha-plus:nothing"))


class CalendarTests(TestCase):
    def test_israel_keeps_one_day_of_yom_tov(self) -> None:
        # Pesach 5787: Thu Apr 22 2027 (and Fri Apr 23 outside Israel)
        start, until = D(2027, 4, 21), D(2027, 4, 25)
        diaspora = list(learning_dates(start, [], until))
        israel = list(learning_dates(start, [], until, "israel"))
        self.assertEqual(diaspora, [D(2027, 4, 21), D(2027, 4, 25)])
        self.assertEqual(israel, [D(2027, 4, 21), D(2027, 4, 23), D(2027, 4, 25)])


@override_settings(**CDN_STORAGE)
class SnapshotTests(TestCase):
    def test_launch_schedules_render_exactly_as_before(self) -> None:
        snapshot.make_data()
        for name, content in snapshot.render().items():
            with self.subTest(name):
                expected = (snapshot.DATA / name).read_bytes()
                self.assertEqual(content.decode(), expected.decode())


def nach(perakim: int = 10) -> None:
    for n in range(1, perakim + 1):
        make_recording(unit=str(n), audio=f"y/{n}.mp3")


@override_settings(**GOOGLE_ON, **CDN_STORAGE, SHNAYIM_START_DATE="2026-12-06")
class FeaturedTests(TestCase):
    def setUp(self) -> None:
        nach()
        call_command("seed_featured_schedules", stdout=io.StringIO())
        self.shnayim = Schedule.objects.get(slug="shnayim-leyom")
        self.learner = make_learner()

    def test_seeding_is_idempotent_and_skips_tracks_not_here_yet(self) -> None:
        out = io.StringIO()
        call_command("seed_featured_schedules", stdout=out)
        self.assertIn("updated shnayim-leyom", out.getvalue())
        self.assertEqual(Schedule.objects.filter(slug="shnayim-leyom").count(), 1)
        self.assertTrue(self.shnayim.is_featured)
        self.assertEqual((self.shnayim.track, self.shnayim.per_day), ("shnayim", 2))
        self.assertEqual(self.shnayim.start_date, D(2026, 12, 6))

    def test_the_list_shows_featured_first_and_the_slug_is_an_alias(self) -> None:
        Schedule.objects.create(name="Legacy", start_date=D(2026, 1, 1))
        with Clock(2026, 12, 7):
            page = self.client.get("/schedules/")
        text = page.content.decode()
        self.assertLess(text.index("Learn together"), text.index("Legacy"))
        self.assertContains(page, 'href="/schedules/shnayim-leyom/"')
        self.assertContains(page, "#00748D")
        with Clock(2026, 12, 7):
            by_slug = self.client.get("/schedules/shnayim-leyom/")
            by_id = self.client.get(f"/schedules/{self.shnayim.id}/")
        self.assertEqual(by_slug.status_code, 200)
        self.assertContains(by_id, f'data-follow="{self.shnayim.id}"')
        self.assertEqual(self.client.get("/schedules/no-such-thing/").status_code, 404)

    def test_the_public_page_is_the_same_for_everyone(self) -> None:
        self.client.force_login(self.learner)
        with Clock(2026, 12, 7):
            page = self.client.get("/schedules/shnayim-leyom/")
        self.assertNotIn("Set-Cookie", page.headers)
        self.assertNotIn("Cookie", page.headers.get("Vary", ""))

    def test_follow_round_trip(self) -> None:
        url = f"/accounts/schedules/{self.shnayim.id}/"
        self.assertEqual(self.client.post(url + "follow/").status_code, 401)
        self.assertEqual(
            self.client.get("/accounts/schedules/following/").status_code, 401
        )
        self.client.force_login(self.learner)
        answer = json.loads(self.client.post(url + "follow/").content)
        self.assertEqual(answer, {"following": [str(self.shnayim.id)]})
        self.client.post(url + "follow/")  # twice is fine
        self.assertEqual(ScheduleFollow.objects.count(), 1)
        following = json.loads(
            self.client.get("/accounts/schedules/following/").content
        )
        self.assertEqual(following["following"], [str(self.shnayim.id)])
        answer = json.loads(self.client.post(url + "unfollow/").content)
        self.assertEqual(answer, {"following": []})

    def test_only_featured_schedules_can_be_followed(self) -> None:
        other = Schedule.objects.create(name="Legacy", start_date=D(2026, 1, 1))
        mine = Schedule.objects.create(
            name="Mine", start_date=D(2026, 1, 1), owner=self.learner
        )
        self.client.force_login(self.learner)
        for schedule in (other, mine):
            response = self.client.post(f"/accounts/schedules/{schedule.id}/follow/")
            self.assertEqual(response.status_code, 404)

    def test_a_follower_has_the_same_two_perakim_as_the_schedule_page(self) -> None:
        ScheduleFollow.objects.create(user=self.learner, schedule=self.shnayim)
        self.client.force_login(self.learner)
        # Tue Dec 8 is the third learning day (Sun 6, Mon 7): perakim 5 and 6
        with Clock(2026, 12, 8, 15):
            page = self.client.get("/schedules/shnayim-leyom/")
            today = self.client.get("/accounts/today/")
        for response in (page, today):
            self.assertContains(response, "Yehoshua 5")
            self.assertContains(response, "Yehoshua 6")
        self.assertNotContains(today, "Yehoshua 4</strong>")
        self.assertContains(today, "following")

    def test_today_for_a_follower_is_in_their_time_zone(self) -> None:
        ScheduleFollow.objects.create(user=self.learner, schedule=self.shnayim)
        settings, _ = LearnerSettings.objects.get_or_create(user=self.learner)
        settings.timezone = "Asia/Jerusalem"
        settings.save()
        self.client.force_login(self.learner)
        # 23:00 UTC on Mon Dec 7 is already Tue Dec 8 in Jerusalem
        with Clock(2026, 12, 7, 23):
            today = self.client.get("/accounts/today/")
        self.assertContains(today, "Yehoshua 5</strong>")

    def test_today_lists_the_own_schedule_and_follows_in_program_order(self) -> None:
        later = Schedule.objects.create(
            name="Another featured",
            start_date=D(2026, 12, 1),
            track="nach",
            is_featured=True,
            slug="another",
        )
        ScheduleFollow.objects.create(user=self.learner, schedule=later)
        ScheduleFollow.objects.create(user=self.learner, schedule=self.shnayim)
        Schedule.objects.create(
            owner=self.learner,
            name="Mine",
            track="tehillim",
            start_date=D(2026, 12, 1),
            timezone="America/New_York",
        )
        self.client.force_login(self.learner)
        with Clock(2026, 12, 8):
            text = self.client.get("/accounts/today/").content.decode()
        # The learner's own (Tehillim, a Nach program) first, then the follows
        self.assertLess(text.index("Tehillim"), text.index("שניים ליום with the"))


class DayPlanDispatchTests(TestCase):
    def test_a_calendar_track_ignores_the_start_date(self) -> None:
        seen: list[tuple[datetime.date, str]] = []

        def plan(day: datetime.date, calendar: str) -> DayPlan:
            seen.append((day, calendar))
            return DayPlan(day, DayKind.LEARN, (), 0, 0)

        register(Track("test-calendar", "T", "", "", (), day_plan=plan, personal=False))
        try:
            schedule = Schedule(
                name="x", start_date=D(2030, 1, 1), track="test-calendar"
            )
            result = schedule_day(schedule, D(2026, 12, 8), [], None, "israel")
            self.assertEqual(result.kind, DayKind.LEARN)
            self.assertEqual(seen, [(D(2026, 12, 8), "israel")])
        finally:
            unregister("test-calendar")
