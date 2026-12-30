"""Follow a schedule: the official schedules on /schedules/, the
/accounts/schedules/ endpoints, and the Today page's list of followed schedules."""

import datetime
import json
import uuid

from django.contrib.auth import get_user_model
from django.http.response import HttpResponseBase
from django.test import Client, TestCase, override_settings

from tssite.progress.api import ScheduleFollow
from tssite.schedules.api import Schedule
from tssite.testing import make_recording

SIGNED_IN = {"GOOGLE_LOGIN_ENABLED": True, "ACCOUNTS_HOST": ""}


def post(client: Client, url: str, body: dict[str, object]) -> HttpResponseBase:
    return client.post(url, json.dumps(body), content_type="application/json")


class OfficialListTests(TestCase):
    def setUp(self) -> None:
        start = datetime.date(2026, 1, 1)
        self.official = Schedule.objects.create(
            name="Tanach Study daily perek",
            start_date=start,
            official=True,
            description="One perek a day, Sunday to Friday.",
        )
        self.other = Schedule.objects.create(name="Shul group", start_date=start)

    def test_official_schedules_come_first_with_their_feed(self) -> None:
        html = self.client.get("/schedules/").content.decode()
        ours, more = html.split('id="all-title"')
        self.assertIn("Tanach Study daily perek", ours)
        self.assertIn("One perek a day, Sunday to Friday.", ours)
        self.assertIn(f'href="/feeds/rss/schedule/{self.official.id}"', ours)
        self.assertNotIn("Shul group", ours)
        self.assertIn("Shul group", more)
        self.assertIn(f'href="/feeds/rss/schedule/{self.other.id}"', more)

    def test_program_pages_are_listed(self) -> None:
        response = self.client.get("/schedules/")
        self.assertContains(response, 'href="/this-week/"')
        self.assertContains(response, 'href="/parasha-study/daily/"')

    def test_the_page_is_the_same_for_everyone(self) -> None:
        with self.settings(**SIGNED_IN):
            visitor = self.client.get("/schedules/").content
            user = get_user_model().objects.create_user("dina", "d@example.com")
            ScheduleFollow.objects.create(user=user, schedule=self.official)
            self.client.force_login(user)
            self.assertEqual(self.client.get("/schedules/").content, visitor)
            self.assertContains(
                self.client.get("/schedules/"),
                'href="/accounts/login/?next=/schedules/">Follow</a>',
                count=2,
            )

    def test_no_follow_link_while_sign_in_is_off(self) -> None:
        with self.settings(GOOGLE_LOGIN_ENABLED=False):
            response = self.client.get("/schedules/")
        self.assertNotContains(response, ">Follow</a>")
        self.assertContains(response, f'data-follow="{self.official.id}"')

    def test_feed_items_have_no_empty_title(self) -> None:
        make_recording(section="yehoshua", unit="1")
        response = self.client.get(f"/feeds/rss/schedule/{self.official.id}")
        self.assertIn(b"Perek 1", response.content)
        self.assertNotIn(b"&lt;b&gt;None", response.content)

    def test_the_old_feed_address_still_works(self) -> None:
        response = self.client.get(f"/feeds/rss/schedule/{self.official.id}")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Tanach Study daily perek", response.content)
        self.assertIn(
            f"<link>http://testserver/schedules/{self.official.id}/</link>".encode(),
            response.content,
        )


@override_settings(**SIGNED_IN)
class FollowTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("dina", "d@example.com")
        self.other = get_user_model().objects.create_user("eli", "e@example.com")
        self.schedule = Schedule.objects.create(
            name="Tanach Study daily perek",
            start_date=datetime.date(2026, 1, 1),
            official=True,
        )
        self.client.force_login(self.user)

    def following(self) -> list[str]:
        result: list[str] = self.client.get("/accounts/schedules/following/").json()[
            "following"
        ]
        return result

    def test_signed_out_gets_401(self) -> None:
        self.client.logout()
        self.assertEqual(
            self.client.get("/accounts/schedules/following/").status_code, 401
        )
        response = post(
            self.client,
            "/accounts/schedules/follow/",
            {"schedule": str(self.schedule.id), "following": True},
        )
        self.assertEqual(response.status_code, 401)

    def test_follow_and_unfollow(self) -> None:
        url = "/accounts/schedules/follow/"
        body: dict[str, object] = {"schedule": str(self.schedule.id), "following": True}
        self.assertEqual(self.following(), [])
        for _ in range(2):  # twice is the same as once
            result = post(self.client, url, body).json()  # type: ignore[attr-defined]
            self.assertTrue(result["following"])
        self.assertEqual(self.following(), [str(self.schedule.id)])
        self.assertEqual(ScheduleFollow.objects.count(), 1)
        body["following"] = False
        result = post(self.client, url, body).json()  # type: ignore[attr-defined]
        self.assertFalse(result["following"])
        self.assertEqual(self.following(), [])

    def test_follows_are_per_learner(self) -> None:
        ScheduleFollow.objects.create(user=self.other, schedule=self.schedule)
        self.assertEqual(self.following(), [])

    def test_unknown_schedule_and_bad_bodies(self) -> None:
        url = "/accounts/schedules/follow/"
        missing = post(
            self.client, url, {"schedule": str(uuid.uuid4()), "following": True}
        )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(
            post(self.client, url, {"schedule": "nope", "following": True}).status_code,
            400,
        )
        self.assertEqual(
            post(self.client, url, {"schedule": str(self.schedule.id)}).status_code,
            400,
        )

    def test_deleting_a_schedule_deletes_its_follows(self) -> None:
        ScheduleFollow.objects.create(user=self.user, schedule=self.schedule)
        self.schedule.delete()
        self.assertEqual(ScheduleFollow.objects.count(), 0)

    def test_today_lists_followed_schedules(self) -> None:
        response = self.client.get("/accounts/today/")
        self.assertContains(response, "You don't follow a schedule yet.")
        ScheduleFollow.objects.create(user=self.user, schedule=self.schedule)
        response = self.client.get("/accounts/today/")
        self.assertContains(
            response,
            f'<a href="/schedules/{self.schedule.id}/">Tanach Study daily perek</a>',
        )
