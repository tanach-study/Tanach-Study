"""Slice 03: tracks and a learner's own schedule."""

import datetime
import random
import zoneinfo
from dataclasses import dataclass

from django.http import HttpResponse
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from tssite.catalog.api import track_units
from tssite.library.api import gematriya, perek_name
from tssite.people.api import Teacher
from tssite.progress.api import LearnerSettings
from tssite.schedules.api import (
    DayKind,
    DayPlan,
    Schedule,
    SchedulePause,
    finish_date,
    get_track,
    holiday_name,
    is_holiday_skip,
    learning_dates,
    local_today,
    schedule_day,
    upcoming_days,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date


@dataclass(frozen=True)
class _Pause:
    start_date: datetime.date
    end_date: datetime.date


def _reference_dates(
    start: datetime.date, pauses: list[_Pause], today: datetime.date, limit: int
) -> list[datetime.date]:
    """The loop Schedule.get_classes ran before this change, verbatim but for
    returning only the dates (`limit` stands for len(classes))."""
    date_iterator = 0
    class_iterator = 0
    curr_date = start + datetime.timedelta(days=date_iterator)
    to_return: list[datetime.date] = []
    while curr_date <= today and class_iterator < limit:
        for pause in pauses:
            if pause.start_date == curr_date:
                pause_dur = pause.end_date - pause.start_date
                skipped_days = pause_dur.days
                if skipped_days == 0:
                    skipped_days = 1
                date_iterator += skipped_days
                curr_date = start + datetime.timedelta(days=date_iterator)
        skip_date = False
        if curr_date.weekday() == 5:
            skip_date = True
        if is_holiday_skip(curr_date):
            skip_date = True
        if skip_date:
            date_iterator += 1
            curr_date = start + datetime.timedelta(days=date_iterator)
            continue
        to_return.append(curr_date)
        date_iterator += 1
        class_iterator += 1
        curr_date = start + datetime.timedelta(days=date_iterator)
    return to_return


class LearningDatesTests(SimpleTestCase):
    def test_the_same_days_as_the_old_loop(self) -> None:
        rng = random.Random(613)
        for _ in range(300):
            start = D(2025, 1, 1) + datetime.timedelta(days=rng.randrange(900))
            today = start + datetime.timedelta(days=rng.randrange(-3, 200))
            pauses = []
            for _p in range(rng.randrange(4)):
                first = start + datetime.timedelta(days=rng.randrange(-5, 150))
                pauses.append(
                    _Pause(first, first + datetime.timedelta(days=rng.randrange(0, 20)))
                )
            limit = (today - start).days + 1
            expected = _reference_dates(start, pauses, today, max(0, limit))
            got = list(learning_dates(start, pauses, today))[: max(0, limit)]
            with self.subTest(start=start, today=today, pauses=pauses):
                self.assertEqual(got, expected)

    def test_shabbat_and_pesach_are_skipped(self) -> None:
        # Pesach 2027 starts Thursday April 22; Shabbat is the 24th
        days = list(learning_dates(D(2027, 4, 21), [], D(2027, 5, 2)))
        self.assertEqual(
            days,
            [D(2027, 4, d) for d in (21, 25, 26, 27, 30)] + [D(2027, 5, 2)],
        )

    def test_rosh_hashana_and_shabbat_together(self) -> None:
        # Rosh Hashana 2026 is Shabbat and Sunday, September 12-13
        days = list(learning_dates(D(2026, 9, 11), [], D(2026, 9, 15)))
        self.assertEqual(days, [D(2026, 9, 11), D(2026, 9, 14), D(2026, 9, 15)])
        self.assertEqual(holiday_name(D(2026, 9, 13)), ("Rosh Hashana", "ראש השנה"))
        self.assertEqual(holiday_name(D(2027, 4, 29)), ("Pesach", "פסח"))
        self.assertIsNone(holiday_name(D(2026, 9, 14)))


class LocalTodayTests(SimpleTestCase):
    def test_today_is_the_learners_own(self) -> None:
        late_utc = datetime.datetime(2026, 12, 6, 23, 30, tzinfo=datetime.UTC)
        self.assertEqual(local_today("Asia/Jerusalem", late_utc), D(2026, 12, 7))
        self.assertEqual(local_today("America/New_York", late_utc), D(2026, 12, 6))
        early_utc = datetime.datetime(2026, 12, 7, 3, 0, tzinfo=datetime.UTC)
        self.assertEqual(local_today("America/Los_Angeles", early_utc), D(2026, 12, 6))
        self.assertEqual(local_today("UTC", early_utc), D(2026, 12, 7))

    def test_an_unknown_zone_is_utc(self) -> None:
        now = datetime.datetime(2026, 12, 6, 23, 30, tzinfo=datetime.UTC)
        self.assertEqual(local_today("Mars/Olympus", now), D(2026, 12, 6))

    def test_friday_night_in_jerusalem_is_shabbat_there(self) -> None:
        # 18:00 UTC Friday is Shabbat in Jerusalem (20:00) but not yet Saturday
        # anywhere west; the rest day follows the learner's own date
        friday = datetime.datetime(2026, 12, 11, 23, 0, tzinfo=datetime.UTC)
        self.assertEqual(local_today("Asia/Jerusalem", friday).weekday(), 5)
        self.assertEqual(local_today("America/New_York", friday).weekday(), 4)
        zoneinfo.ZoneInfo("Asia/Jerusalem")  # the zone database is installed


class TrackTests(TestCase):
    def test_one_step_per_perek_from_the_first_series(self) -> None:
        make_recording(unit="0")  # an introduction: not a step
        one = make_recording(unit="1")
        make_recording(unit="1", series="second")  # a second series: not played
        two_a = make_recording(unit="2", part="a")
        two_b = make_recording(unit="2", part="b")
        testing = Teacher.objects.create(title="Mr.", fname="T", lname="Testing")
        make_recording(unit="3", teacher=testing)
        steps = track_units(("neviim_rishonim",))
        self.assertEqual(
            [step.recording_ids for step in steps],
            [(one.pk,), (two_a.pk, two_b.pk)],
        )

    def test_tanach_order_across_sefarim(self) -> None:
        make_recording(division="ketuvim", section="tehillim", unit="1")
        make_recording(section="yehoshua", unit="1")
        nach = get_track("nach")
        tehillim = get_track("tehillim")
        assert nach is not None
        assert tehillim is not None
        self.assertEqual(len(nach.units()), 2)
        self.assertEqual(len(tehillim.units()), 1)

    def test_one_sefer_tracks(self) -> None:
        make_recording(section="yehoshua", section_title="Yehoshua")
        track = get_track("sefer:yehoshua")
        assert track is not None
        self.assertEqual(track.name, "Yehoshua")
        self.assertIsNone(get_track("sefer:nonexistent"))
        self.assertIsNone(get_track("something-else"))


@dataclass(frozen=True)
class _Plan:
    start_date: datetime.date
    track: str = "nach"
    per_day: int = 1


class ScheduleDayTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n))
        self.units = track_units(("neviim_rishonim",))

    def day(
        self, plan: _Plan, day: datetime.date, pauses: list[_Pause] | None = None
    ) -> DayPlan:
        return schedule_day(plan, day, pauses or [], self.units)

    def test_counts_learning_days_only(self) -> None:
        plan = _Plan(D(2026, 12, 6))  # a Sunday
        today = self.day(plan, D(2026, 12, 13))  # the next Sunday
        self.assertEqual(today.kind, DayKind.LEARN)
        self.assertEqual(today.done_before, 6)  # Sun to Fri
        self.assertEqual(today.steps, (self.units[6],))
        self.assertEqual(today.percent, 60)

    def test_shabbat_is_a_rest_day_with_the_next_perek_waiting(self) -> None:
        plan = _Plan(D(2026, 12, 6))
        shabbat = self.day(plan, D(2026, 12, 12))
        self.assertEqual(shabbat.kind, DayKind.REST)
        self.assertEqual(shabbat.reason, ("Shabbat", "שבת"))
        self.assertEqual(shabbat.next_day, D(2026, 12, 13))
        self.assertEqual(shabbat.steps, (self.units[6],))

    def test_yom_tov_is_named(self) -> None:
        plan = _Plan(D(2027, 4, 21))
        pesach = self.day(plan, D(2027, 4, 22))
        self.assertEqual(pesach.kind, DayKind.REST)
        self.assertEqual(pesach.reason, ("Pesach", "פסח"))
        self.assertEqual(pesach.next_day, D(2027, 4, 25))

    def test_a_pause(self) -> None:
        plan = _Plan(D(2026, 12, 6))
        pauses = [_Pause(D(2026, 12, 8), D(2026, 12, 10))]
        paused = self.day(plan, D(2026, 12, 9), pauses)
        self.assertEqual(paused.kind, DayKind.REST)
        self.assertEqual(paused.reason, ("Paused", "הפסקה"))
        self.assertEqual(paused.next_day, D(2026, 12, 10))

    def test_two_a_day(self) -> None:
        plan = _Plan(D(2026, 12, 6), per_day=2)
        tuesday = self.day(plan, D(2026, 12, 8))
        self.assertEqual(tuesday.steps, (self.units[4], self.units[5]))
        self.assertEqual(tuesday.done_before, 4)

    def test_not_started_and_finished(self) -> None:
        plan = _Plan(D(2026, 12, 6))
        before = self.day(plan, D(2026, 12, 1))
        self.assertEqual(before.kind, DayKind.NOT_STARTED)
        self.assertEqual(before.next_day, D(2026, 12, 6))
        self.assertEqual(before.steps, (self.units[0],))
        after = self.day(plan, D(2027, 1, 30))
        self.assertEqual(after.kind, DayKind.FINISHED)
        self.assertEqual(after.done_before, 10)

    def test_finish_date_and_preview(self) -> None:
        # 10 perakim from Sunday Dec 6: Sun-Fri, then Sun-Wed
        self.assertEqual(finish_date(D(2026, 12, 6), 1, 10), D(2026, 12, 16))
        self.assertEqual(finish_date(D(2026, 12, 6), 2, 10), D(2026, 12, 10))
        days = upcoming_days(D(2026, 12, 11), 1, self.units, 3)
        self.assertEqual(
            [d for d, _ in days], [D(2026, 12, 11), D(2026, 12, 13), D(2026, 12, 14)]
        )


class HebrewTests(SimpleTestCase):
    def test_perek_numbers(self) -> None:
        cases = {
            1: "א׳",
            10: "י׳",
            15: "ט״ו",
            16: "ט״ז",
            27: "כ״ז",
            119: "קי״ט",
            150: "ק״נ",
        }
        for n, expected in cases.items():
            with self.subTest(n=n):
                self.assertEqual(gematriya(n), expected)

    def test_perek_names(self) -> None:
        self.assertEqual(perek_name("shemuel1", "3"), "שמואל א ג׳")
        self.assertEqual(perek_name("unknown", "3"), "")


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class MySchedulePageTests(TestCase):
    def setUp(self) -> None:
        for n in range(1, 6):
            make_recording(unit=str(n))
        self.learner = make_learner()
        self.client.force_login(self.learner)
        self.today = timezone.now().date()

    def create(self, **fields: object) -> HttpResponse:
        data: dict[str, object] = {
            "track": "nach",
            "start_date": self.today.isoformat(),
            "per_day": "1",
            "timezone": "America/New_York",
        }
        data.update(fields)
        response = self.client.post("/accounts/schedule/new/", data)
        assert isinstance(response, HttpResponse)
        return response

    def test_no_schedule_goes_to_the_form(self) -> None:
        response = self.client.get("/accounts/schedule/")
        self.assertRedirects(response, "/accounts/schedule/new/")
        form = self.client.get("/accounts/schedule/new/")
        self.assertContains(form, "What would you like to learn?")
        self.assertContains(form, 'value="sefer:yehoshua"')
        self.assertIn("no-store", form["Cache-Control"])

    def test_making_a_schedule(self) -> None:
        response = self.create()
        self.assertRedirects(
            response, "/accounts/today/", fetch_redirect_response=False
        )
        schedule = Schedule.objects.get(owner=self.learner)
        self.assertEqual(
            (schedule.track, schedule.per_day, schedule.timezone, schedule.active),
            ("nach", 1, "America/New_York", True),
        )
        self.assertEqual(
            LearnerSettings.objects.get(user=self.learner).timezone,
            "America/New_York",
        )
        page = self.client.get("/accounts/schedule/")
        self.assertContains(page, "All of Nach")
        self.assertContains(page, "Coming up")

    def test_a_new_schedule_archives_the_old(self) -> None:
        self.create()
        self.create(track="sefer:yehoshua", per_day="2")
        rows = list(
            Schedule.objects.filter(owner=self.learner)
            .order_by("created_at")
            .values_list("track", "active")
        )
        self.assertEqual(rows, [("nach", False), ("sefer:yehoshua", True)])

    def test_one_sefer_without_the_script(self) -> None:
        self.create(track="sefer", sefer="sefer:yehoshua")
        self.assertEqual(Schedule.objects.get().track, "sefer:yehoshua")

    def test_bad_input_is_shown_again(self) -> None:
        cases: list[dict[str, object]] = [
            {"track": "nope"},
            {"start_date": "2001-01-01"},
            {"per_day": "4"},  # 1, 2, 3 or 5 (5: own-pace Mishna, spec 16)
        ]
        for fields in cases:
            with self.subTest(fields=fields):
                self.assertEqual(self.create(**fields).status_code, 400)
        self.assertFalse(Schedule.objects.exists())

    def test_an_unknown_time_zone_is_utc(self) -> None:
        self.create(timezone="Mars/Olympus")
        self.assertEqual(Schedule.objects.get().timezone, "UTC")

    def test_preview(self) -> None:
        response = self.client.get(
            "/accounts/schedule/preview/?track=nach&start=2026-12-11&per_day=1"
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 5)
        self.assertEqual(body["finish"], "2026-12-16")
        self.assertEqual(
            [d["date"] for d in body["days"]][:2], ["2026-12-11", "2026-12-13"]
        )
        self.assertEqual(body["days"][0]["perakim"][0]["hebrew"], "יהושע א׳")
        bad = self.client.get("/accounts/schedule/preview/?track=nope&start=x")
        self.assertEqual(bad.status_code, 400)

    def test_visitors_are_sent_to_sign_in(self) -> None:
        self.client.logout()
        response = self.client.get("/accounts/schedule/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        preview = self.client.get("/accounts/schedule/preview/?track=nach")
        self.assertEqual(preview.status_code, 401)

    def test_a_learners_schedule_is_not_public(self) -> None:
        self.create()
        mine = Schedule.objects.get()
        public = Schedule.objects.create(name="Shul cycle", start_date=self.today)
        listing = self.client.get("/schedules/")
        self.assertContains(listing, "Shul cycle")
        self.assertNotContains(listing, f"/schedules/{mine.id}/")
        self.assertEqual(self.client.get(f"/schedules/{mine.id}/").status_code, 404)
        self.assertEqual(
            self.client.get(f"/feeds/rss/schedule/{mine.id}").status_code, 404
        )
        self.assertEqual(self.client.get(f"/schedules/{public.id}/").status_code, 200)

    def test_pauses_go_with_the_schedule(self) -> None:
        self.create()
        mine = Schedule.objects.get()
        SchedulePause.objects.create(
            schedule=mine, start_date=self.today, end_date=self.today
        )
        self.assertEqual(self.client.get("/accounts/schedule/").status_code, 200)
