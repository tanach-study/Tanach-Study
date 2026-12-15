"""Mark a perek learned: the /accounts/progress/ endpoints, and that the perek
page stays the same (and cacheable) for everyone."""

import json

from django.contrib.auth import get_user_model
from django.http.response import HttpResponseBase
from django.test import Client, TestCase, override_settings

from tssite.progress.api import LearningDay, UnitCompletion
from tssite.testing import make_recording

SIGNED_IN = {"GOOGLE_LOGIN_ENABLED": True, "ACCOUNTS_HOST": ""}


def post(client: Client, url: str, body: dict[str, object]) -> HttpResponseBase:
    return client.post(url, json.dumps(body), content_type="application/json")


@override_settings(**SIGNED_IN)
class LearnedTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("dina", "d@example.com")
        self.other = get_user_model().objects.create_user("eli", "e@example.com")
        self.recording = make_recording(section="shofetim", unit="6")
        self.second_part = make_recording(section="shofetim", unit="6", part="b")
        self.next_perek = make_recording(section="shofetim", unit="7")
        self.client.force_login(self.user)

    def test_signed_out_gets_401(self) -> None:
        self.client.logout()
        response = post(
            self.client, "/accounts/progress/learned/", {"recording": self.recording.pk}
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            self.client.get("/accounts/progress/?recordings=1").status_code, 401
        )

    def test_mark_counts_each_time_and_all_parts_of_the_perek(self) -> None:
        url = "/accounts/progress/learned/"
        first = post(self.client, url, {"recording": self.recording.pk}).json()  # type: ignore[attr-defined]
        self.assertEqual(first["times"], 1)
        second = post(self.client, url, {"recording": self.second_part.pk}).json()  # type: ignore[attr-defined]
        self.assertEqual(second["times"], 2)
        status = self.client.get(
            f"/accounts/progress/?recordings={self.recording.pk},{self.next_perek.pk}"
        ).json()["learned"]
        self.assertEqual(status[str(self.recording.pk)]["times"], 2)
        self.assertEqual(status[str(self.next_perek.pk)]["times"], 0)
        self.assertIsNone(status[str(self.next_perek.pk)]["last"])

    def test_the_day_counts_toward_a_streak(self) -> None:
        post(
            self.client,
            "/accounts/progress/learned/",
            {"recording": self.recording.pk},
        )
        day = LearningDay.objects.get(user=self.user)
        self.assertEqual(day.units_learned, 1)
        self.assertTrue(day.counts)

    def test_undo_takes_back_only_the_latest(self) -> None:
        for _ in range(2):
            post(
                self.client,
                "/accounts/progress/learned/",
                {"recording": self.recording.pk},
            )
        result = post(
            self.client,
            "/accounts/progress/learned/undo/",
            {"recording": self.recording.pk},
        ).json()  # type: ignore[attr-defined]
        self.assertEqual(result["times"], 1)
        self.assertEqual(UnitCompletion.objects.filter(user=self.user).count(), 1)

    def test_learners_only_see_their_own(self) -> None:
        post(
            self.client,
            "/accounts/progress/learned/",
            {"recording": self.recording.pk},
        )
        self.client.force_login(self.other)
        status = self.client.get(
            f"/accounts/progress/?recordings={self.recording.pk}"
        ).json()["learned"]
        self.assertEqual(status[str(self.recording.pk)]["times"], 0)

    def test_bad_requests(self) -> None:
        url = "/accounts/progress/learned/"
        self.assertEqual(post(self.client, url, {"recording": 99999}).status_code, 404)
        self.assertEqual(post(self.client, url, {"recording": 0}).status_code, 400)
        self.assertEqual(post(self.client, url, {"nope": 1}).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(
            self.client.get("/accounts/progress/?recordings=x").status_code, 400
        )

    def test_responses_are_never_cached(self) -> None:
        response = self.client.get(
            f"/accounts/progress/?recordings={self.recording.pk}"
        )
        self.assertIn("no-store", response["Cache-Control"])

    def test_signed_in_hint_cookie(self) -> None:
        response = self.client.get(
            f"/accounts/progress/?recordings={self.recording.pk}"
        )
        self.assertEqual(response.cookies["ts_signed_in"].value, "1")

    def test_the_perek_page_is_the_same_for_everyone(self) -> None:
        url = "/tanach-study/perakim/shofetim/6/"
        signed_in = self.client.get(url)
        self.assertEqual(signed_in.status_code, 200)
        self.assertContains(signed_in, f'data-recording-id="{self.recording.pk}"')
        self.assertNotIn("Set-Cookie", signed_in.headers)
        self.assertNotIn("Cookie", signed_in.get("Vary", ""))
        self.client.logout()
        self.assertEqual(self.client.get(url).content, signed_in.content)
