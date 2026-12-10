"""Slice 02: resume where you stopped, and mark a perek learned."""

import datetime
from collections.abc import Mapping

from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.progress.api import (
    LearningDay,
    RecordingPosition,
    UnitCompletion,
    latest_unfinished,
    learned_for,
    mark_learned,
    save_position,
    undo_learned,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

DAY = datetime.date(2026, 12, 7)


class ProgressServiceTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.recording = make_recording()

    def test_a_save_keeps_the_place_and_the_furthest_point(self) -> None:
        save_position(self.learner, self.recording.pk, 600, 1800, 15, DAY)
        saved = save_position(self.learner, self.recording.pk, 120, 1800, 15, DAY)
        assert saved is not None
        row = RecordingPosition.objects.get()
        self.assertEqual(
            (row.position_seconds, row.furthest_seconds, row.duration_seconds),
            (120, 600, 1800),
        )
        self.assertTrue(saved.resumable)

    def test_listening_adds_up_on_the_day_but_is_capped_per_save(self) -> None:
        save_position(self.learner, self.recording.pk, 15, 1800, 15, DAY)
        save_position(self.learner, self.recording.pk, 30, 1800, 15, DAY)
        save_position(self.learner, self.recording.pk, 45, 1800, 5000, DAY)
        day = LearningDay.objects.get(user=self.learner, day=DAY)
        self.assertEqual(day.listened_seconds, 15 + 15 + 120)

    def test_the_position_stays_inside_the_recording(self) -> None:
        save_position(self.learner, self.recording.pk, 9999, 1800, 0, DAY)
        self.assertEqual(RecordingPosition.objects.get().position_seconds, 1800)

    def test_no_such_recording(self) -> None:
        self.assertIsNone(save_position(self.learner, 999999, 1, 2, 0, DAY))
        self.assertIsNone(mark_learned(self.learner, 999999, DAY, timezone.now()))
        self.assertIsNone(undo_learned(self.learner, 999999))

    def test_resumable_only_away_from_the_ends(self) -> None:
        cases = {5: False, 10: True, 1790: True, 1795: False}
        for position, expected in cases.items():
            with self.subTest(position=position):
                saved = save_position(
                    self.learner, self.recording.pk, position, 1800, 0, DAY
                )
                assert saved is not None
                self.assertEqual(saved.resumable, expected)

    def test_learned_counts_every_time_and_undo_takes_back_one(self) -> None:
        now = timezone.now()
        mark_learned(self.learner, self.recording.pk, DAY, now)
        learned = mark_learned(self.learner, self.recording.pk, DAY, now)
        assert learned is not None
        self.assertEqual(learned.times, 2)
        self.assertEqual(LearningDay.objects.get().units_learned, 2)
        after = undo_learned(self.learner, self.recording.pk)
        assert after is not None
        self.assertEqual(after.times, 1)

    def test_learned_belongs_to_the_perek_not_the_recording(self) -> None:
        part_b = make_recording(part="b")
        mark_learned(self.learner, self.recording.pk, DAY, timezone.now())
        # Part b is a different part of the same perek: learned too
        self.assertEqual(learned_for(self.learner, [part_b.pk])[part_b.pk].times, 1)
        other = make_recording(unit="2")
        self.assertEqual(learned_for(self.learner, [other.pk])[other.pk].times, 0)

    def test_learners_see_only_their_own(self) -> None:
        other = make_learner("leah")
        mark_learned(other, self.recording.pk, DAY, timezone.now())
        save_position(other, self.recording.pk, 600, 1800, 0, DAY)
        self.assertEqual(
            learned_for(self.learner, [self.recording.pk])[self.recording.pk].times,
            0,
        )
        self.assertIsNone(latest_unfinished(self.learner))
        undo_learned(self.learner, self.recording.pk)
        self.assertEqual(UnitCompletion.objects.filter(user=other).count(), 1)

    def test_latest_unfinished_is_the_last_one_left_partway(self) -> None:
        second = make_recording(unit="2")
        save_position(self.learner, self.recording.pk, 600, 1800, 0, DAY)
        save_position(self.learner, second.pk, 1799, 1800, 0, DAY)  # finished
        latest = latest_unfinished(self.learner)
        assert latest is not None
        self.assertEqual(latest.recording_id, self.recording.pk)


@override_settings(**GOOGLE_ON)
class ProgressEndpointTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.recording = make_recording()
        self.client.force_login(self.learner)

    def post(self, path: str, body: Mapping[str, object]) -> dict[str, object]:
        response = self.client.post(path, body, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        result: dict[str, object] = response.json()
        return result

    def test_save_then_read_back(self) -> None:
        self.post(
            "/accounts/progress/position/",
            {
                "recording": self.recording.pk,
                "position": 872.4,
                "duration": 1800,
                "listened": 15,
                "day": DAY.isoformat(),
            },
        )
        response = self.client.get(
            f"/accounts/progress/?recordings={self.recording.pk},424242"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        body = response.json()
        self.assertEqual(
            body["positions"],
            {
                str(self.recording.pk): {
                    "position": 872,
                    "duration": 1800,
                    "resumable": True,
                }
            },
        )
        self.assertEqual(
            body["learned"], {str(self.recording.pk): {"times": 0, "last": None}}
        )

    def test_the_day_comes_from_the_learner_within_a_day_of_utc(self) -> None:
        today = timezone.now().date()
        self.post(
            "/accounts/progress/position/",
            {
                "recording": self.recording.pk,
                "position": 30,
                "listened": 30,
                "day": today.isoformat(),
            },
        )
        self.post(
            "/accounts/progress/position/",
            {
                "recording": self.recording.pk,
                "position": 60,
                "listened": 30,
                "day": "2001-01-01",
            },
        )
        self.assertEqual(
            list(LearningDay.objects.values_list("day", "listened_seconds")),
            [(today, 60)],
        )

    def test_mark_learned_and_undo(self) -> None:
        body = {"recording": self.recording.pk}
        first = self.post("/accounts/progress/learned/", body)
        self.assertEqual(first["times"], 1)
        self.assertEqual(first["last"], timezone.now().date().isoformat())
        self.assertEqual(self.post("/accounts/progress/learned/", body)["times"], 2)
        self.assertEqual(
            self.post("/accounts/progress/learned/undo/", body)["times"], 1
        )

    def test_bad_requests(self) -> None:
        cases: list[tuple[str, object]] = [
            ("/accounts/progress/position/", {"recording": self.recording.pk}),
            ("/accounts/progress/position/", {"recording": "x", "position": 1}),
            (
                "/accounts/progress/position/",
                {"recording": self.recording.pk, "position": -1},
            ),
            (
                "/accounts/progress/learned/",
                {"recording": self.recording.pk, "extra": 1},
            ),
            ("/accounts/progress/learned/", "not json"),
        ]
        for path, body in cases:
            with self.subTest(path=path, body=body):
                response = self.client.post(path, body, content_type="application/json")
                self.assertEqual(response.status_code, 400)
        response = self.client.get("/accounts/progress/?recordings=1,abc")
        self.assertEqual(response.status_code, 400)

    def test_unknown_recording_is_a_404(self) -> None:
        response = self.client.post(
            "/accounts/progress/learned/",
            {"recording": 999999},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)

    def test_a_visitor_gets_a_401_and_nothing_is_saved(self) -> None:
        self.client.logout()
        for path in ("/accounts/progress/position/", "/accounts/progress/learned/"):
            with self.subTest(path=path):
                response = self.client.post(
                    path,
                    {"recording": self.recording.pk, "position": 1},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get("/accounts/progress/").status_code, 401)
        self.assertFalse(RecordingPosition.objects.exists())
        self.assertFalse(UnitCompletion.objects.exists())

    def test_writes_need_the_csrf_token(self) -> None:
        client = self.client_class(enforce_csrf_checks=True)
        client.force_login(self.learner)
        response = client.post(
            "/accounts/progress/learned/",
            {"recording": self.recording.pk},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_get_only_and_post_only(self) -> None:
        self.assertEqual(self.client.post("/accounts/progress/").status_code, 405)
        self.assertEqual(
            self.client.get("/accounts/progress/learned/").status_code, 405
        )


@override_settings(**GOOGLE_ON)
class SignedInHintTests(TestCase):
    def test_set_for_a_learner_on_accounts_pages(self) -> None:
        self.client.force_login(make_learner())
        response = self.client.get("/accounts/whoami/")
        cookie = response.cookies["ts_signed_in"]
        self.assertEqual(cookie.value, "1")
        self.assertFalse(cookie["httponly"])
        # Not set again once the browser has it
        again = self.client.get("/accounts/whoami/")
        self.assertNotIn("ts_signed_in", again.cookies)

    def test_cleared_once_nobody_is_signed_in(self) -> None:
        self.client.cookies["ts_signed_in"] = "1"
        response = self.client.get("/accounts/whoami/")
        self.assertEqual(response.cookies["ts_signed_in"].value, "")

    def test_never_set_on_a_public_page(self) -> None:
        self.client.force_login(make_learner())
        response = self.client.get("/")
        self.assertNotIn("ts_signed_in", response.cookies)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class PerekPageTests(TestCase):
    def test_players_carry_their_recording_and_the_page_has_the_pill(self) -> None:
        recording = make_recording(audio="archives/yehoshua-1.mp3")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'data-recording-id="{recording.pk}"', count=2)
        self.assertContains(response, "data-learned ")
        self.assertContains(response, "web/js/progress.js")

    def test_the_page_is_the_same_signed_in_or_not(self) -> None:
        make_recording()
        anonymous = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.client.force_login(make_learner())
        signed_in = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertEqual(anonymous.content, signed_in.content)
        self.assertNotIn("Cookie", signed_in.get("Vary", ""))
