"""Spec 10: the release 2 tables (one migration for the whole week)."""

import datetime

from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from tssite.content.api import DailyPost, Language, PerekSummary, Status
from tssite.progress.api import LearnerSettings
from tssite.schedules.api import Calendar, Schedule, ScheduleFollow
from tssite.testing import make_learner, make_recording


class OldCodePathTests(TestCase):
    def test_the_launch_release_can_still_insert_a_schedule(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_schedule (id, name, start_date) VALUES (%s, %s, %s)",
                ["0f1e2d3c4b5a69788796a5b4c3d2e1f0", "Old", "2026-01-01"],
            )
        schedule = Schedule.objects.get(name="Old")
        self.assertEqual(schedule.calendar, Calendar.DIASPORA)
        self.assertFalse(schedule.is_featured)
        self.assertEqual(schedule.slug, "")

    def test_the_launch_release_can_still_insert_learner_settings(self) -> None:
        user = make_learner()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_learnersettings (user_id, timezone, reminder_enabled,"
                " reminder_time, unsubscribe_token) VALUES (%s, %s, %s, %s, %s)",
                [user.pk, "UTC", False, "07:00", "aa1e2d3c4b5a69788796a5b4c3d2e1f0"],
            )
        self.assertEqual(LearnerSettings.objects.get(user=user).calendar, "diaspora")


class SlugTests(TestCase):
    def test_many_schedules_may_have_no_slug(self) -> None:
        Schedule.objects.create(name="A", start_date=datetime.date(2026, 1, 1))
        Schedule.objects.create(name="B", start_date=datetime.date(2026, 1, 1))
        self.assertEqual(Schedule.objects.filter(slug="").count(), 2)

    def test_a_slug_is_unique(self) -> None:
        Schedule.objects.create(
            name="A", start_date=datetime.date(2026, 1, 1), slug="shnayim-leyom"
        )
        with transaction.atomic(), self.assertRaises(IntegrityError):
            Schedule.objects.create(
                name="B", start_date=datetime.date(2026, 1, 1), slug="shnayim-leyom"
            )


class DeletionTests(TestCase):
    def setUp(self) -> None:
        self.user = make_learner()
        self.schedule = Schedule.objects.create(
            name="Shnayim", start_date=datetime.date(2026, 1, 1), is_featured=True
        )
        self.unit = make_recording().part.unit
        ScheduleFollow.objects.create(user=self.user, schedule=self.schedule)
        PerekSummary.objects.create(
            unit=self.unit,
            language=Language.HEBREW,
            body="יהושע נכנס לארץ",
            created_by=self.user,
        )
        DailyPost.objects.create(
            day=datetime.date(2026, 12, 7),
            schedule=self.schedule,
            body_he="שלום",
            created_by=self.user,
        )

    def test_deleting_a_user_removes_their_follows_and_keeps_what_they_wrote(
        self,
    ) -> None:
        self.user.delete()
        self.assertFalse(ScheduleFollow.objects.exists())
        summary = PerekSummary.objects.get()
        self.assertIsNone(summary.created_by)
        self.assertEqual(summary.body, "יהושע נכנס לארץ")
        self.assertIsNone(DailyPost.objects.get().created_by)

    def test_deleting_a_schedule_removes_its_follows_and_posts(self) -> None:
        self.schedule.delete()
        self.assertFalse(ScheduleFollow.objects.exists())
        self.assertFalse(DailyPost.objects.exists())
        self.assertTrue(PerekSummary.objects.exists())

    def test_one_follow_one_post_and_one_summary_per_key(self) -> None:
        with transaction.atomic(), self.assertRaises(IntegrityError):
            ScheduleFollow.objects.create(user=self.user, schedule=self.schedule)
        with transaction.atomic(), self.assertRaises(IntegrityError):
            DailyPost.objects.create(
                day=datetime.date(2026, 12, 7), schedule=self.schedule
            )
        with transaction.atomic(), self.assertRaises(IntegrityError):
            PerekSummary.objects.create(
                unit=self.unit, language=Language.HEBREW, body="x"
            )

    def test_new_text_starts_as_a_draft(self) -> None:
        self.assertEqual(PerekSummary.objects.get().status, Status.DRAFT)
        self.assertEqual(DailyPost.objects.get().status, Status.DRAFT)


class AdminTests(TestCase):
    def test_staff_write_summaries_in_either_direction(self) -> None:
        admin_user = make_learner("staff", is_staff=True, is_superuser=True)
        self.client.force_login(admin_user)
        page = self.client.get("/admin/tssite/pereksummary/add/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'dir="auto"')
        page = self.client.get("/admin/tssite/dailypost/add/")
        self.assertContains(page, 'dir="auto"', count=2)

    def test_follows_are_read_only(self) -> None:
        admin_user = make_learner("staff", is_staff=True, is_superuser=True)
        self.client.force_login(admin_user)
        self.assertEqual(
            self.client.get("/admin/tssite/schedulefollow/add/").status_code, 403
        )
