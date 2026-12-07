"""Slice 01: the learner tables, the private endpoints and deleting an account."""

import datetime
import io
import os
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.progress.api import (
    LearnerSettings,
    LearningDay,
    RecordingPosition,
    UnitCompletion,
)
from tssite.schedules.api import Schedule, SchedulePause
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording
from web.views.private import local_day


@override_settings(**GOOGLE_ON)
class WhoAmITests(TestCase):
    def test_a_visitor_is_told_nobody_is_signed_in(self) -> None:
        response = self.client.get("/accounts/whoami/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json(), {"signed_in": False})
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["X-Robots-Tag"], "noindex")

    def test_a_learner_gets_their_name_and_a_csrf_token(self) -> None:
        self.client.force_login(make_learner())
        response = self.client.get("/accounts/whoami/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["signed_in"])
        self.assertEqual(body["name"], "Dina")
        self.assertTrue(body["csrf"])
        self.assertIn("private", response["Cache-Control"])

    def test_the_token_works_for_a_post(self) -> None:
        # The CSRF cookie is HttpOnly; scripts send the token from whoami
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(make_learner())
        token = client.get("/accounts/whoami/").json()["csrf"]
        blocked = client.post("/accounts/delete/")
        self.assertEqual(blocked.status_code, 403)
        allowed = client.post("/accounts/delete/", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(allowed.status_code, 302)


class PrivateEndpointsOffTests(TestCase):
    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_they_are_a_404_while_sign_in_is_off(self) -> None:
        for path in ("/accounts/whoami/", "/accounts/delete/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)


@override_settings(**GOOGLE_ON)
class DeleteAccountTests(TestCase):
    def test_it_asks_first(self) -> None:
        self.client.force_login(make_learner())
        response = self.client.get("/accounts/delete/")
        self.assertContains(response, "Delete my account")
        self.assertIn("no-store", response["Cache-Control"])

    def test_it_needs_a_sign_in(self) -> None:
        response = self.client.get("/accounts/delete/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_deleting_removes_everything_about_the_learner(self) -> None:
        learner = make_learner()
        other = make_learner("avi")
        recording = make_recording()
        for user in (learner, other):
            RecordingPosition.objects.create(
                user=user, recording=recording, position_seconds=30
            )
            UnitCompletion.objects.create(
                user=user,
                unit=recording.part.unit,
                completed_at=datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC),
            )
            LearningDay.objects.create(user=user, day=datetime.date(2026, 12, 1))
            LearnerSettings.objects.create(user=user)
        own = Schedule.objects.create(
            name="Mine", start_date=datetime.date(2026, 12, 1), owner=learner
        )
        SchedulePause.objects.create(
            schedule=own,
            start_date=datetime.date(2026, 12, 10),
            end_date=datetime.date(2026, 12, 12),
        )
        public = Schedule.objects.create(
            name="Everyone", start_date=datetime.date(2026, 1, 1)
        )

        self.client.force_login(learner)
        response = self.client.post("/accounts/delete/")
        self.assertRedirects(
            response, "/?account=deleted", fetch_redirect_response=False
        )

        self.assertFalse(type(learner).objects.filter(pk=learner.pk).exists())
        for model in (RecordingPosition, UnitCompletion, LearningDay, LearnerSettings):
            with self.subTest(model=model.__name__):
                self.assertEqual(model.objects.count(), 1)
                self.assertEqual(model.objects.get().user, other)
        self.assertEqual(list(Schedule.objects.all()), [public])
        self.assertFalse(SchedulePause.objects.exists())
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_staff_cannot_delete_themselves_here(self) -> None:
        staff = make_learner("staff", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.post("/accounts/delete/").status_code, 403)
        self.assertTrue(type(staff).objects.filter(pk=staff.pk).exists())

    def test_the_account_page_links_to_it(self) -> None:
        self.client.force_login(make_learner())
        self.assertContains(self.client.get("/accounts/profile/"), "/accounts/delete/")


class ScheduleSchemaTests(TestCase):
    def test_a_schedule_with_pauses_can_be_deleted(self) -> None:
        # The pause's foreign key used to be SET_DEFAULT to None on a required
        # column, so this raised an IntegrityError.
        schedule = Schedule.objects.create(
            name="S", start_date=datetime.date(2026, 1, 1)
        )
        SchedulePause.objects.create(
            schedule=schedule,
            start_date=datetime.date(2026, 1, 5),
            end_date=datetime.date(2026, 1, 6),
        )
        schedule.delete()
        self.assertFalse(SchedulePause.objects.exists())

    def test_the_previous_release_can_still_insert_a_schedule(self) -> None:
        # While a deploy runs, the old container (which knows none of the new
        # columns) keeps serving the admin; the database fills in the defaults.
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_schedule (id, name, start_date) VALUES (%s, %s, %s)",
                ["0f1e2d3c4b5a69788796a5b4c3d2e1f0", "Old", "2026-01-01"],
            )
        schedule = Schedule.objects.get(name="Old")
        self.assertEqual(schedule.track, "nach")
        self.assertEqual(schedule.per_day, 1)
        self.assertEqual(schedule.timezone, "UTC")
        self.assertTrue(schedule.active)
        self.assertIsNone(schedule.owner)

    def test_existing_schedules_are_public_and_walk_nach(self) -> None:
        schedule = Schedule.objects.create(
            name="S", start_date=datetime.date(2026, 1, 1)
        )
        self.assertIsNone(schedule.owner)
        self.assertEqual((schedule.track, schedule.per_day), ("nach", 1))


class LearnerModelTests(TestCase):
    def test_a_day_counts_after_a_minute_or_a_perek(self) -> None:
        learner = make_learner()
        day = LearningDay(user=learner, day=datetime.date(2026, 12, 1))
        self.assertFalse(day.counts)
        day.listened_seconds = 59
        self.assertFalse(day.counts)
        day.listened_seconds = 60
        self.assertTrue(day.counts)
        self.assertTrue(LearningDay(user=learner, day=day.day, units_learned=1).counts)

    def test_settings_get_their_own_unsubscribe_token(self) -> None:
        a = LearnerSettings.objects.create(user=make_learner())
        b = LearnerSettings.objects.create(user=make_learner("avi"))
        self.assertNotEqual(a.unsubscribe_token, b.unsubscribe_token)
        self.assertEqual((a.timezone, a.reminder_enabled), ("UTC", False))
        self.assertEqual(a.reminder_time, datetime.time(7, 0))


class LocalDayTests(SimpleTestCase):
    NOW = datetime.datetime(2026, 12, 6, 2, 30, tzinfo=datetime.UTC)

    def test_the_browsers_date_is_believed_within_a_day(self) -> None:
        # 9:30 pm in New York is already the 6th in UTC
        self.assertEqual(
            local_day(datetime.date(2026, 12, 5), self.NOW), datetime.date(2026, 12, 5)
        )
        self.assertEqual(
            local_day(datetime.date(2026, 12, 7), self.NOW), datetime.date(2026, 12, 7)
        )

    def test_anything_further_off_falls_back_to_utc(self) -> None:
        self.assertEqual(
            local_day(datetime.date(2026, 11, 1), self.NOW), datetime.date(2026, 12, 6)
        )
        self.assertEqual(local_day(None, self.NOW), datetime.date(2026, 12, 6))


@override_settings(**CDN_STORAGE, DEBUG=True)
class SeedDemoDataTests(TestCase):
    @override_settings(DEBUG=False)
    def test_it_refuses_outside_development(self) -> None:
        with mock.patch.dict(os.environ, {"CI": ""}), self.assertRaises(CommandError):
            call_command("seed_demo_data", stdout=_Sink())

    def test_it_fills_an_empty_database_once(self) -> None:
        call_command("seed_demo_data", stdout=_Sink())
        perek_pages = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertEqual(perek_pages.status_code, 200)
        with self.assertRaises(CommandError):
            call_command("seed_demo_data", stdout=_Sink())


class _Sink:
    def write(self, text: str) -> int:
        return len(text)

    def flush(self) -> None:
        pass


@override_settings(**GOOGLE_ON)
class DevLoginTests(TestCase):
    @override_settings(DEBUG=True)
    def test_the_cookie_signs_in_a_learner(self) -> None:
        out = io.StringIO()
        call_command("dev_login", "rivka", stdout=out)
        name, key = out.getvalue().strip().split("=", 1)
        self.client.cookies[name] = key
        response = self.client.get("/accounts/whoami/")
        self.assertEqual(response.json()["name"], "Rivka")

    def test_it_refuses_outside_development(self) -> None:
        with self.assertRaises(CommandError):
            call_command("dev_login", "rivka", stdout=io.StringIO())

    @override_settings(DEBUG=True)
    def test_never_for_staff(self) -> None:
        make_learner("boss", is_staff=True)
        with self.assertRaises(CommandError):
            call_command("dev_login", "boss", stdout=io.StringIO())
