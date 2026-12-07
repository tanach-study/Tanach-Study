"""Slice 05: completion, streaks and My learning."""

import datetime
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from tssite.progress.api import (
    LearningDay,
    compute_streak,
    is_rest_day,
    learning_summary,
    mark_learned,
    save_position,
    streak_for,
)
from tssite.schedules.api import Schedule, SchedulePause
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
NOW = datetime.datetime(2026, 12, 9, 12, tzinfo=datetime.UTC)


def weekdays_only(day: datetime.date) -> bool:
    return day.weekday() == 5


class ComputeStreakTests(SimpleTestCase):
    def test_nothing_yet(self) -> None:
        streak = compute_streak([], D(2026, 12, 9))
        self.assertEqual((streak.current, streak.best, streak.today), (0, 0, False))

    def test_consecutive_days(self) -> None:
        days = [D(2026, 12, 7), D(2026, 12, 8), D(2026, 12, 9)]
        streak = compute_streak(days, D(2026, 12, 9), weekdays_only)
        self.assertEqual((streak.current, streak.best, streak.today), (3, 3, True))

    def test_today_not_done_yet_keeps_the_streak_alive(self) -> None:
        days = [D(2026, 12, 7), D(2026, 12, 8)]
        streak = compute_streak(days, D(2026, 12, 9), weekdays_only)
        self.assertEqual((streak.current, streak.today), (2, False))

    def test_a_missed_day_breaks_it(self) -> None:
        days = [D(2026, 12, 3), D(2026, 12, 4), D(2026, 12, 8), D(2026, 12, 9)]
        streak = compute_streak(days, D(2026, 12, 9), weekdays_only)
        self.assertEqual((streak.current, streak.best), (2, 2))

    def test_shabbat_does_not_break_it(self) -> None:
        # Thursday, Friday, (Shabbat), Sunday, Monday
        days = [D(2026, 12, 10), D(2026, 12, 11), D(2026, 12, 13), D(2026, 12, 14)]
        streak = compute_streak(days, D(2026, 12, 14))
        self.assertEqual(streak.current, 4)

    def test_yom_tov_does_not_break_it(self) -> None:
        # Pesach 2027: Thu 22, Fri 23 (yom tov) and Shabbat 24
        days = [D(2027, 4, 21), D(2027, 4, 25)]
        self.assertTrue(is_rest_day(D(2027, 4, 22)))
        self.assertEqual(compute_streak(days, D(2027, 4, 25)).current, 2)

    def test_learning_on_a_rest_day_counts(self) -> None:
        days = [D(2026, 12, 11), D(2026, 12, 12), D(2026, 12, 13)]
        self.assertEqual(compute_streak(days, D(2026, 12, 13)).current, 3)

    def test_the_best_streak_is_kept(self) -> None:
        days = [D(2026, 11, d) for d in (1, 2, 3, 4, 5, 6)] + [D(2026, 12, 9)]
        streak = compute_streak(days, D(2026, 12, 9))
        self.assertEqual((streak.current, streak.best), (1, 6))

    def test_future_days_are_ignored(self) -> None:
        streak = compute_streak([D(2026, 12, 10)], D(2026, 12, 9))
        self.assertEqual(streak.current, 0)


class CountingTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.recording = make_recording()

    def test_a_minute_of_listening_counts_less_does_not(self) -> None:
        save_position(self.learner, self.recording.pk, 59, 1800, 59, D(2026, 12, 8))
        save_position(self.learner, self.recording.pk, 60, 1800, 60, D(2026, 12, 9))
        self.assertFalse(LearningDay.objects.get(day=D(2026, 12, 8)).counts)
        self.assertEqual(streak_for(self.learner, D(2026, 12, 9)).current, 1)

    def test_marking_learned_counts(self) -> None:
        mark_learned(self.learner, self.recording.pk, D(2026, 12, 9), NOW)
        self.assertTrue(streak_for(self.learner, D(2026, 12, 9)).today)

    def test_a_schedule_pause_does_not_break_it(self) -> None:
        mark_learned(self.learner, self.recording.pk, D(2026, 12, 7), NOW)
        mark_learned(self.learner, self.recording.pk, D(2026, 12, 10), NOW)
        paused = {D(2026, 12, 8), D(2026, 12, 9)}
        self.assertEqual(streak_for(self.learner, D(2026, 12, 10), paused).current, 2)
        self.assertEqual(streak_for(self.learner, D(2026, 12, 10)).current, 1)

    def test_summary(self) -> None:
        other = make_recording(unit="2")
        mark_learned(self.learner, self.recording.pk, D(2026, 12, 7), NOW)
        mark_learned(self.learner, self.recording.pk, D(2026, 12, 8), NOW)
        mark_learned(self.learner, other.pk, D(2026, 12, 8), NOW)
        save_position(self.learner, other.pk, 100, 1800, 100, D(2026, 12, 8))
        summary = learning_summary(self.learner)
        self.assertEqual(
            (summary.perakim, summary.completions, summary.days), (2, 3, 2)
        )
        self.assertEqual(summary.listened_seconds, 100)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class MyLearningPageTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [make_recording(unit=str(n)) for n in range(1, 6)]
        make_recording(division="ketuvim", section="tehillim", section_title="Tehillim")
        self.learner = make_learner()
        self.client.force_login(self.learner)

    def test_it_is_private(self) -> None:
        self.client.logout()
        self.assertEqual(self.client.get("/accounts/me/").status_code, 302)

    def test_an_empty_start(self) -> None:
        response = self.client.get("/accounts/me/")
        self.assertContains(response, "Your learning starts here")
        self.assertContains(response, 'class="cell"', count=6)
        self.assertIn("no-store", response["Cache-Control"])

    def test_the_map_and_totals(self) -> None:
        for recording in self.recordings[:2]:
            mark_learned(self.learner, recording.pk, D(2026, 12, 9), NOW)
        with mock.patch("web.views.me._now", return_value=NOW):
            response = self.client.get("/accounts/me/")
        self.assertContains(response, "2 perakim learned")
        self.assertContains(response, 'class="cell learned"', count=2)
        self.assertContains(response, "2/5")
        self.assertContains(response, "תהלים")
        self.assertContains(response, "Today counts")

    def test_the_streak_chip_on_today(self) -> None:
        Schedule.objects.create(
            owner=self.learner, name="Nach", start_date=D(2026, 12, 6)
        )
        mark_learned(self.learner, self.recordings[0].pk, D(2026, 12, 8), NOW)
        with mock.patch("web.views.today._now", return_value=NOW):
            response = self.client.get("/accounts/today/")
        self.assertContains(response, "1-day streak")
        self.assertContains(response, "learn today to keep it going")

    def test_paused_days_are_rest_on_the_page(self) -> None:
        schedule = Schedule.objects.create(
            owner=self.learner, name="Nach", start_date=D(2026, 12, 1)
        )
        SchedulePause.objects.create(
            schedule=schedule, start_date=D(2026, 12, 6), end_date=D(2026, 12, 9)
        )
        mark_learned(self.learner, self.recordings[0].pk, D(2026, 12, 4), NOW)
        mark_learned(self.learner, self.recordings[1].pk, D(2026, 12, 9), NOW)
        with mock.patch("web.views.me._now", return_value=NOW):
            response = self.client.get("/accounts/me/")
        stat = (
            response.content.decode().split("Day streak")[0].rsplit("stat-value", 1)[1]
        )
        self.assertIn(">2<", stat)
