"""Spec 24: pause a schedule, add it to a calendar (ICS), and catch up."""

import datetime
import uuid
from unittest import mock

from django.contrib.auth.models import User
from django.http.response import HttpResponseBase
from django.test import TestCase, override_settings

from tssite.catalog.api import TrackUnit, track_units
from tssite.progress.api import (
    UnitCompletion,
    catch_up_queue,
    mark_learned,
    shift_schedule,
)
from tssite.schedules.api import (
    DayKind,
    PauseError,
    Schedule,
    SchedulePause,
    add_pause,
    is_holiday_skip,
    learning_dates,
    remove_pause,
    schedule_day,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
SITE = "https://www.example.com"
ON = override_settings(REMINDER_SITE_URL=SITE, **GOOGLE_ON, **CDN_STORAGE)


def utc(year: int, month: int, day: int, hour: int = 15) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, tzinfo=datetime.UTC)


def make_nach(count: int = 14) -> list[int]:
    return [
        make_recording(unit=str(n), audio=f"y/{n}.mp3").pk for n in range(1, count + 1)
    ]


def nach_units() -> list[TrackUnit]:
    return track_units(["neviim_rishonim"])


def own_schedule(user: User, start: datetime.date = D(2026, 12, 6)) -> Schedule:
    return Schedule.objects.create(
        owner=user,
        name="All of Nach",
        track="nach",
        start_date=start,
        timezone="America/New_York",
    )


def unit_on(schedule: Schedule, day: datetime.date) -> int:
    plan = schedule_day(schedule, day, list(schedule.schedulepause_set.all()))
    assert plan.kind == DayKind.LEARN
    return plan.steps[0].unit_id


class PauseTests(TestCase):
    def setUp(self) -> None:
        self.units = make_nach()
        self.user = make_learner("dina")
        self.schedule = own_schedule(self.user)

    def test_a_pause_is_stored_as_the_day_the_class_resumes(self) -> None:
        pause = add_pause(self.schedule, D(2026, 12, 10), D(2026, 12, 16))
        self.assertEqual(
            (pause.start_date, pause.end_date), (D(2026, 12, 10), D(2026, 12, 17))
        )
        one_day = add_pause(self.schedule, D(2026, 12, 20), D(2026, 12, 20))
        self.assertEqual(one_day.end_date, D(2026, 12, 21))

    def test_a_seven_day_pause_moves_the_next_lesson_by_its_learning_days(self) -> None:
        before = unit_on(self.schedule, D(2026, 12, 17))
        add_pause(self.schedule, D(2026, 12, 10), D(2026, 12, 16))
        after = unit_on(self.schedule, D(2026, 12, 17))
        units = [u.unit_id for u in nach_units()]
        # Thursday to the next Wednesday holds six learning days (Shabbat is not one)
        self.assertEqual(units.index(before) - units.index(after), 6)
        self.assertEqual(units.index(after), 4)

    def test_the_shift_matches_a_count_of_the_learning_days_inside(self) -> None:
        # Sukkot 2026: yom tov falls inside this pause too
        schedule = own_schedule(self.user, D(2026, 9, 6))
        first, last = D(2026, 9, 24), D(2026, 10, 7)
        inside = [
            first + datetime.timedelta(days=n) for n in range((last - first).days + 1)
        ]
        learning = [
            d for d in inside if d.weekday() != 5 and not is_holiday_skip(d, "diaspora")
        ]
        self.assertLess(len(learning), len(inside) - 2)
        resume = last + datetime.timedelta(days=1)
        plain = learning_dates(schedule.start_date, [], resume)
        index_plain = (
            list(plain).index(resume)
            if resume in learning_dates(schedule.start_date, [], resume)
            else -1
        )
        add_pause(schedule, first, last)
        paused = list(
            learning_dates(
                schedule.start_date, schedule.schedulepause_set.all(), resume
            )
        )
        self.assertEqual(index_plain - paused.index(resume), len(learning))

    def test_a_pause_that_ends_on_shabbat_resumes_on_sunday(self) -> None:
        add_pause(self.schedule, D(2026, 12, 8), D(2026, 12, 12))
        pauses = list(self.schedule.schedulepause_set.all())
        self.assertEqual(
            schedule_day(self.schedule, D(2026, 12, 12), pauses).kind, DayKind.REST
        )
        sunday = schedule_day(self.schedule, D(2026, 12, 13), pauses)
        self.assertEqual(sunday.kind, DayKind.LEARN)
        self.assertEqual(sunday.done_before, 2)

    def test_refused_pauses(self) -> None:
        cases = [
            (D(2026, 12, 10), D(2026, 12, 9), "before it starts"),
            (D(2026, 12, 10), D(2027, 2, 20), "at most 60 days"),
            (D(2026, 11, 20), D(2026, 12, 1), "before your schedule starts"),
        ]
        for first, last, words in cases:
            with self.assertRaisesRegex(PauseError, words):
                add_pause(self.schedule, first, last)
        add_pause(self.schedule, D(2026, 12, 10), D(2026, 12, 16))
        for first, last in (
            (D(2026, 12, 16), D(2026, 12, 18)),
            (D(2026, 12, 8), D(2026, 12, 10)),
            (D(2026, 12, 11), D(2026, 12, 12)),
        ):
            with self.assertRaisesRegex(PauseError, "overlaps"):
                add_pause(self.schedule, first, last)
        # the day after is fine, and exactly sixty days is allowed
        add_pause(self.schedule, D(2026, 12, 17), D(2027, 2, 14))
        self.assertEqual(self.schedule.schedulepause_set.count(), 2)

    def test_removing_a_pause_brings_the_lessons_back(self) -> None:
        pause = add_pause(self.schedule, D(2026, 12, 10), D(2026, 12, 16))
        self.assertTrue(remove_pause(self.schedule, pause.id))
        self.assertEqual(unit_on(self.schedule, D(2026, 12, 17)), self.units_index(10))
        self.assertFalse(remove_pause(self.schedule, pause.id))
        stranger = own_schedule(make_learner("eli"))
        again = add_pause(self.schedule, D(2026, 12, 10), D(2026, 12, 11))
        self.assertFalse(remove_pause(stranger, again.id))

    def units_index(self, n: int) -> int:
        return nach_units()[n].unit_id


class CatchUpTests(TestCase):
    def setUp(self) -> None:
        self.recordings = make_nach()
        self.user = make_learner("dina")
        self.schedule = own_schedule(self.user)

    def waiting(
        self, today: datetime.date = D(2026, 12, 9)
    ) -> list[tuple[int, datetime.date]]:
        units = [u.unit_id for u in nach_units()]
        return [
            (units.index(w.unit.unit_id) + 1, w.due)
            for w in catch_up_queue(self.user, self.schedule, today)
        ]

    def test_exactly_the_unlearned_past_lessons_oldest_first(self) -> None:
        self.assertEqual(
            self.waiting(),
            [(1, D(2026, 12, 6)), (2, D(2026, 12, 7)), (3, D(2026, 12, 8))],
        )
        mark_learned(self.user, self.recordings[1], D(2026, 12, 7), utc(2026, 12, 7))
        self.assertEqual(self.waiting(), [(1, D(2026, 12, 6)), (3, D(2026, 12, 8))])

    def test_nothing_is_waiting_on_the_first_day_or_before(self) -> None:
        self.assertEqual(self.waiting(D(2026, 12, 6)), [])
        self.assertEqual(self.waiting(D(2026, 12, 1)), [])

    def test_what_was_learned_before_the_schedule_began_does_not_count(self) -> None:
        mark_learned(self.user, self.recordings[0], D(2026, 12, 1), utc(2026, 12, 1))
        self.assertEqual(self.waiting()[0][0], 1)

    def test_shabbat_is_not_a_missed_day(self) -> None:
        self.assertEqual(len(self.waiting(D(2026, 12, 13))), 6)

    def test_per_day_two_lists_both_perakim_of_a_day(self) -> None:
        Schedule.objects.filter(pk=self.schedule.pk).update(per_day=2)
        self.schedule.refresh_from_db()
        got = self.waiting(D(2026, 12, 8))
        self.assertEqual([n for n, _ in got], [1, 2, 3, 4])
        self.assertEqual(
            [d for _, d in got], [D(2026, 12, 6)] * 2 + [D(2026, 12, 7)] * 2
        )

    def test_shift_empties_the_queue_and_today_shows_the_first_unlearned(self) -> None:
        mark_learned(self.user, self.recordings[1], D(2026, 12, 7), utc(2026, 12, 7))
        today = D(2026, 12, 9)
        self.assertTrue(shift_schedule(self.user, self.schedule, today))
        self.assertEqual(self.waiting(today), [])
        pause = SchedulePause.objects.get()
        self.assertEqual((pause.start_date, pause.end_date), (D(2026, 12, 6), today))
        self.assertEqual(unit_on(self.schedule, today), nach_units()[0].unit_id)
        # nothing to shift the second time, and no second pause
        self.assertFalse(shift_schedule(self.user, self.schedule, today))
        self.assertEqual(SchedulePause.objects.count(), 1)

    def test_shift_folds_in_a_pause_it_touches_and_has_no_sixty_day_cap(self) -> None:
        SchedulePause.objects.create(
            schedule=self.schedule, start_date=D(2026, 12, 7), end_date=D(2026, 12, 9)
        )
        # a long absence: more than sixty days
        today = D(2027, 3, 1)
        self.assertTrue(shift_schedule(self.user, self.schedule, today))
        pause = SchedulePause.objects.get()
        self.assertEqual((pause.start_date, pause.end_date), (D(2026, 12, 6), today))
        self.assertEqual(self.waiting(today), [])

    def test_a_calendar_driven_track_has_no_queue(self) -> None:
        Schedule.objects.filter(pk=self.schedule.pk).update(track="parasha-daily")
        self.schedule.refresh_from_db()
        self.assertEqual(catch_up_queue(self.user, self.schedule, D(2026, 12, 9)), [])


def unfold(text: str) -> list[str]:
    return text.replace("\r\n ", "").split("\r\n")


def validate(text: str) -> list[dict[str, str]]:
    """A small RFC 5545 check: CRLF endings, folded lines within 75 octets, one
    VCALENDAR holding VEVENTs with the required properties. Returns the events."""
    assert text.endswith("\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    lines = unfold(text)[:-1]
    assert lines[0] == "BEGIN:VCALENDAR"
    assert lines[-1] == "END:VCALENDAR"
    assert "VERSION:2.0" in lines
    assert any(line.startswith("PRODID:") for line in lines)
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in lines[1:-1]:
        if line == "BEGIN:VEVENT":
            assert current is None
            current = {}
        elif line == "END:VEVENT":
            assert current is not None
            for required in (
                "UID",
                "DTSTAMP",
                "DTSTART;VALUE=DATE",
                "DTEND;VALUE=DATE",
                "SUMMARY",
            ):
                assert required in current, required
            events.append(current)
            current = None
        elif current is not None:
            key, _, value = line.partition(":")
            current[key] = value
    assert current is None
    return events


@ON
class CalendarFeedTests(TestCase):
    def setUp(self) -> None:
        make_nach(70)
        self.user = make_learner("dina")
        self.schedule = own_schedule(self.user)
        self.client.force_login(self.user)
        clock = mock.patch("tssite.feeds.ics_views._now", return_value=utc(2026, 12, 8))
        clock.start()
        self.addCleanup(clock.stop)
        page_clock = mock.patch(
            "web.views.schedule_tools._now", return_value=utc(2026, 12, 8)
        )
        page_clock.start()
        self.addCleanup(page_clock.stop)

    def token(self) -> uuid.UUID:
        self.client.post(
            f"/accounts/schedule/{self.schedule.id}/calendar/", {"action": "on"}
        )
        self.schedule.refresh_from_db()
        assert self.schedule.feed_token is not None
        return self.schedule.feed_token

    def test_the_feed_is_private_and_valid(self) -> None:
        token = self.token()
        response = self.client.get(f"/feeds/ics/schedule/{token}.ics")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertTrue(response.headers["Content-Type"].startswith("text/calendar"))
        text = response.content.decode()
        events = validate(text)
        self.assertIn("X-WR-CALNAME:Tanach Study: All of Nach", unfold(text))
        self.assertEqual(events[0]["DTSTART;VALUE=DATE"], "20261208")
        self.assertEqual(events[0]["DTEND;VALUE=DATE"], "20261209")
        # Hebrew first, then English, as the spec has it
        self.assertEqual(events[0]["SUMMARY"], "יהושע ג׳ · Yehoshua 3")
        self.assertEqual(events[0]["URL"], f"{SITE}/tanach-study/perakim/yehoshua/3/")
        self.assertTrue(events[0]["UID"].startswith(str(self.schedule.id)))

    def test_no_events_on_shabbat_and_at_most_sixty_days(self) -> None:
        text = self.client.get(
            f"/feeds/ics/schedule/{self.token()}.ics"
        ).content.decode()
        days = [e["DTSTART;VALUE=DATE"] for e in validate(text)]
        self.assertNotIn("20261212", days)  # Shabbat
        self.assertNotIn("20261219", days)
        self.assertIn("20261211", days)
        self.assertLessEqual(len(days), 60)
        self.assertEqual(days, sorted(days))
        self.assertLessEqual(max(days), "20270205")

    def test_a_pause_leaves_no_events_and_a_summary_per_perek_when_two_a_day(
        self,
    ) -> None:
        add_pause(self.schedule, D(2026, 12, 9), D(2026, 12, 11))
        text = self.client.get(
            f"/feeds/ics/schedule/{self.token()}.ics"
        ).content.decode()
        days = [e["DTSTART;VALUE=DATE"] for e in validate(text)]
        self.assertNotIn("20261209", days)
        self.assertNotIn("20261211", days)
        Schedule.objects.filter(pk=self.schedule.pk).update(per_day=2)
        text = self.client.get(
            f"/feeds/ics/schedule/{self.token()}.ics"
        ).content.decode()
        first = validate(text)[0]
        self.assertEqual(first["SUMMARY"].count("Yehoshua"), 2)

    def test_a_wrong_token_is_a_404_and_still_not_cached(self) -> None:
        self.token()
        response = self.client.get(f"/feeds/ics/schedule/{uuid.uuid4()}.ics")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            self.client.get("/feeds/ics/schedule/not-a-token.ics").status_code, 404
        )

    def test_a_schedule_with_no_token_has_no_feed(self) -> None:
        self.assertIsNone(self.schedule.feed_token)
        self.assertEqual(
            self.client.get(f"/feeds/ics/schedule/{self.schedule.id}.ics").status_code,
            404,
        )

    def test_a_new_link_stops_the_old_one_and_off_stops_both(self) -> None:
        old = self.token()
        self.client.post(
            f"/accounts/schedule/{self.schedule.id}/calendar/", {"action": "new"}
        )
        self.schedule.refresh_from_db()
        new = self.schedule.feed_token
        assert new is not None
        self.assertNotEqual(old, new)
        self.assertEqual(
            self.client.get(f"/feeds/ics/schedule/{old}.ics").status_code, 404
        )
        self.assertEqual(
            self.client.get(f"/feeds/ics/schedule/{new}.ics").status_code, 200
        )
        self.client.post(
            f"/accounts/schedule/{self.schedule.id}/calendar/", {"action": "off"}
        )
        self.assertEqual(
            self.client.get(f"/feeds/ics/schedule/{new}.ics").status_code, 404
        )

    def test_an_archived_schedule_feed_is_gone(self) -> None:
        token = self.token()
        Schedule.objects.filter(pk=self.schedule.pk).update(active=False)
        self.assertEqual(
            self.client.get(f"/feeds/ics/schedule/{token}.ics").status_code, 404
        )

    def test_no_token_means_no_new_one_from_new(self) -> None:
        self.client.post(
            f"/accounts/schedule/{self.schedule.id}/calendar/", {"action": "new"}
        )
        self.schedule.refresh_from_db()
        self.assertIsNotNone(self.schedule.feed_token)

    def test_the_featured_feed_is_public_and_cacheable(self) -> None:
        Schedule.objects.create(
            owner=None,
            name="Nach for all",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
            is_featured=True,
            slug="nach-for-all",
        )
        self.client.logout()
        response = self.client.get("/feeds/ics/featured/nach-for-all.ics")
        self.assertEqual(response.status_code, 200)
        self.assertIn("public", response.headers["Cache-Control"])
        self.assertIn("s-maxage", response.headers["Cache-Control"])
        validate(response.content.decode())
        self.assertEqual(
            self.client.get("/feeds/ics/featured/nope.ics").status_code, 404
        )
        # a learner's own schedule is not served on the featured address
        self.assertEqual(
            self.client.get("/feeds/ics/featured/all-of-nach.ics").status_code, 404
        )

    def test_the_page_shows_the_link_and_how_to_add_it(self) -> None:
        token = self.token()
        page = self.client.get("/accounts/schedule/")
        self.assertContains(page, f"{SITE}/feeds/ics/schedule/{token}.ics")
        self.assertContains(
            page, f"webcal://www.example.com/feeds/ics/schedule/{token}.ics"
        )
        self.assertContains(page, "calendar.google.com/calendar/r?cid=webcal")
        self.assertContains(page, "Make a new link")


@ON
class ScheduleToolsPageTests(TestCase):
    def setUp(self) -> None:
        self.recordings = make_nach()
        self.user = make_learner("dina")
        self.schedule = own_schedule(self.user)
        self.client.force_login(self.user)
        for target in ("web.views.schedule_tools._now", "web.views.today._now"):
            patcher = mock.patch(target, return_value=utc(2026, 12, 9))
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch("django.utils.timezone.now", return_value=utc(2026, 12, 9))
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(
        self,
        path: str,
        data: dict[str, str] | None = None,
        sid: uuid.UUID | None = None,
    ) -> HttpResponseBase:
        return self.client.post(
            f"/accounts/schedule/{sid or self.schedule.id}/{path}", data or {}
        )

    def test_add_and_remove_a_pause_from_the_page(self) -> None:
        response = self.post("pauses/", {"first": "2026-12-14", "last": "2026-12-16"})
        self.assertEqual(response.status_code, 302)
        page = self.client.get("/accounts/schedule/?note=paused")
        self.assertContains(page, "Paused. Your lessons pick up again afterwards.")
        self.assertContains(page, "Mon, Dec 14 to Wed, Dec 16")
        pause = SchedulePause.objects.get()
        self.assertEqual(pause.end_date, D(2026, 12, 17))
        self.post(f"pauses/{pause.id}/delete/")
        self.assertFalse(SchedulePause.objects.exists())

    def test_a_bad_pause_says_why(self) -> None:
        response = self.post("pauses/", {"first": "2026-12-16", "last": "2026-12-14"})
        self.assertIn("pause_error=", response.headers["Location"])
        page = self.client.get(response.headers["Location"])
        self.assertContains(page, "can&#x27;t end before it starts")
        self.assertFalse(SchedulePause.objects.exists())
        bad = self.post("pauses/", {"first": "soon"})
        self.assertIn("note=bad_date", bad.headers["Location"])

    def test_a_single_date_pauses_that_one_day(self) -> None:
        self.post("pauses/", {"first": "2026-12-14"})
        pause = SchedulePause.objects.get()
        self.assertEqual(
            (pause.start_date, pause.end_date), (D(2026, 12, 14), D(2026, 12, 15))
        )

    def test_only_the_owner_can_use_the_tools(self) -> None:
        stranger = make_learner("eli")
        other = own_schedule(stranger)
        pause = add_pause(other, D(2026, 12, 14), D(2026, 12, 15))
        for path, data in (
            ("pauses/", {"first": "2026-12-14", "last": "2026-12-15"}),
            (f"pauses/{pause.id}/delete/", {}),
            ("calendar/", {"action": "on"}),
            ("catch-up/shift/", {}),
        ):
            self.assertEqual(self.post(path, data, sid=other.id).status_code, 404, path)
        self.assertTrue(SchedulePause.objects.filter(pk=pause.pk).exists())
        other.refresh_from_db()
        self.assertIsNone(other.feed_token)

    def test_signed_out_goes_to_sign_in(self) -> None:
        self.client.logout()
        response = self.post("pauses/", {"first": "2026-12-14"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.headers["Location"])

    def test_get_is_not_allowed(self) -> None:
        self.assertEqual(
            self.client.get(
                f"/accounts/schedule/{self.schedule.id}/pauses/"
            ).status_code,
            405,
        )

    def test_the_schedule_page_lists_what_is_waiting_and_shifts(self) -> None:
        mark_learned(self.user, self.recordings[1], D(2026, 12, 7), utc(2026, 12, 7))
        page = self.client.get("/accounts/schedule/")
        self.assertContains(page, "You have 2 perakim waiting")
        self.assertContains(page, "Shift my schedule instead")
        self.assertContains(page, "No rush")
        shifted = self.post("catch-up/shift/")
        self.assertIn("note=shifted", shifted.headers["Location"])
        again = self.client.get("/accounts/schedule/")
        self.assertNotContains(again, "perakim waiting")
        self.assertNotContains(again, "Shift my schedule instead")
        self.assertIn("note=nothing", self.post("catch-up/shift/").headers["Location"])

    def test_today_says_how_many_are_waiting_without_alarm(self) -> None:
        page = self.client.get("/accounts/today/")
        self.assertContains(page, "You have 3 perakim waiting")
        self.assertContains(page, "Catch up at your pace")
        self.assertContains(page, "/accounts/schedule/#catch-up")
        body = page.content.decode()
        waiting = body[body.index("catch-up") :]
        self.assertNotIn("behind", waiting.split("</section>")[0])
        self.assertNotRegex(waiting.split("</section>")[0], r"(?i)red|late|overdue")

    def test_after_the_shift_today_shows_the_first_unlearned_perek(self) -> None:
        self.post("catch-up/shift/")
        page = self.client.get("/accounts/today/")
        self.assertNotContains(page, "waiting")
        self.assertContains(page, "Yehoshua 1")

    def test_waiting_perakim_marked_learned_leave_the_queue(self) -> None:
        self.assertEqual(UnitCompletion.objects.count(), 0)
        mark_learned(self.user, self.recordings[0], D(2026, 12, 9), utc(2026, 12, 9))
        page = self.client.get("/accounts/today/")
        self.assertContains(page, "You have 2 perakim waiting")
