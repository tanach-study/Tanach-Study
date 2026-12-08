"""Specs 69 and 71: the Release 11 tables, siyum certificates and weekly goals."""

import datetime

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.progress.api import (
    Device,
    GroupMember,
    LearningGroup,
    Siyum,
    WeeklyGoal,
    check_siyum,
    goal_progress,
    mark_learned,
    save_goal,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

DAY = datetime.date(2026, 12, 8)  # a Tuesday
ON = override_settings(SIYUM_ENABLED=True, WEEKLY_GOALS_ENABLED=True, **GOOGLE_ON)


def ruth() -> list[int]:
    """The four perakim of Ruth, one recording each."""
    return [
        make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit=str(n)
        ).pk
        for n in range(1, 5)
    ]


class FoundationTests(TestCase):
    def test_deleting_an_account_removes_its_groups_and_memberships(self) -> None:
        owner = make_learner("rav")
        member = make_learner("dina")
        group = LearningGroup.objects.create(name="Shul נביא group", owner=owner)
        GroupMember.objects.create(group=group, user=owner, role="owner")
        GroupMember.objects.create(group=group, user=member)
        other = LearningGroup.objects.create(name="Chavruta", owner=member)
        GroupMember.objects.create(group=other, user=owner)
        WeeklyGoal.objects.create(user=owner, perakim_per_week=8)
        Device.objects.create(user=owner, platform="ios", push_token="t")
        owner.delete()
        self.assertFalse(LearningGroup.objects.filter(pk=group.pk).exists())
        self.assertEqual(GroupMember.objects.filter(group=other).count(), 0)
        self.assertTrue(LearningGroup.objects.filter(pk=other.pk).exists())
        self.assertEqual(WeeklyGoal.objects.count(), 0)
        self.assertEqual(Device.objects.count(), 0)

    def test_one_membership_per_account_but_several_children(self) -> None:
        parent = make_learner("abba")
        family = LearningGroup.objects.create(
            name="Family", kind="family", owner=parent
        )
        GroupMember.objects.create(group=family, user=parent, role="parent")
        GroupMember.objects.create(
            group=family, user=parent, role="child", display_name="Moshe"
        )
        GroupMember.objects.create(
            group=family, user=parent, role="child", display_name="Rivka"
        )
        self.assertEqual(family.members.count(), 3)


class SiyumTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.ids = ruth()

    def test_marking_the_last_perek_of_ruth_makes_one_siyum(self) -> None:
        now = timezone.now()
        for rid in self.ids[:3]:
            mark_learned(self.learner, rid, DAY, now)
        unit = make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="4"
        ).part.unit_id
        self.assertIsNone(check_siyum(self.learner, self.ids[0], DAY))
        mark_learned(self.learner, self.ids[3], DAY, now)
        siyum = check_siyum(self.learner, unit, DAY)
        assert siyum is not None
        self.assertEqual(siyum.book.slug if siyum.book else "", "ruth")
        # Marking again does not make another one
        self.assertIsNone(check_siyum(self.learner, unit, DAY))
        self.assertEqual(Siyum.objects.count(), 1)

    @ON
    def test_the_endpoint_returns_the_celebration_and_the_certificate_prints(
        self,
    ) -> None:
        self.client.force_login(self.learner)
        for rid in self.ids[:3]:
            response = self.client.post(
                "/accounts/progress/learned/",
                {"recording": rid, "day": DAY.isoformat()},
                content_type="application/json",
            )
            self.assertNotIn("siyum", response.json())
        response = self.client.post(
            "/accounts/progress/learned/",
            {"recording": self.ids[3], "day": DAY.isoformat()},
            content_type="application/json",
        )
        siyum = response.json()["siyum"]
        self.assertTrue(siyum["url"].startswith("/accounts/siyum/"))
        page = self.client.get(siyum["url"])
        self.assertContains(page, "מזל טוב")
        self.assertContains(page, "Ruth")
        self.assertContains(page, "רות")
        self.assertContains(page, "תם ונשלם")
        self.assertEqual(page["Cache-Control"].count("no-store"), 1)
        # Sephardic wording first, and it is the default
        html = page.content.decode()
        self.assertLess(html.index("תזכו למצוות"), html.index("יישר כחכם"))
        # The learner puts a Hebrew name on it
        self.client.post(siyum["url"], {"name": "דינה כהן", "formula": "yasher"})
        row = Siyum.objects.get()
        self.assertEqual((row.certificate_name, row.formula), ("דינה כהן", "yasher"))

    @ON
    def test_someone_elses_certificate_is_a_404(self) -> None:
        now = timezone.now()
        for rid in self.ids:
            mark_learned(self.learner, rid, DAY, now)
        unit = make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="1"
        ).part.unit_id
        siyum = check_siyum(self.learner, unit, DAY)
        assert siyum is not None
        self.client.force_login(make_learner("someone"))
        self.assertEqual(
            self.client.get(f"/accounts/siyum/{siyum.pk}/").status_code, 404
        )

    @override_settings(**GOOGLE_ON, **CDN_STORAGE)
    def test_off_by_default(self) -> None:
        self.client.force_login(self.learner)
        response = self.client.post(
            "/accounts/progress/learned/",
            {"recording": self.ids[0], "day": DAY.isoformat()},
            content_type="application/json",
        )
        self.assertNotIn("siyum", response.json())
        self.assertEqual(self.client.get("/accounts/siyum/").status_code, 404)
        self.assertEqual(
            self.client.post("/accounts/goals/", {"perakim": 5}).status_code, 404
        )
        self.assertNotContains(self.client.get("/accounts/me/"), "Weekly goal")


class GoalTests(TestCase):
    def setUp(self) -> None:
        self.learner: User = make_learner()

    def test_progress_counts_this_week_and_is_never_failed(self) -> None:
        self.assertIsNone(goal_progress(self.learner, DAY))
        save_goal(self.learner, 2, None)
        recording = make_recording()
        progress = goal_progress(self.learner, DAY)
        assert progress is not None
        self.assertEqual((progress.perakim_done, progress.reached), (0, False))
        now = timezone.now()
        mark_learned(self.learner, recording.pk, DAY, now)
        mark_learned(self.learner, recording.pk, DAY - datetime.timedelta(days=1), now)
        progress = goal_progress(self.learner, DAY)
        assert progress is not None
        self.assertEqual((progress.perakim_done, progress.reached), (2, True))
        self.assertEqual(progress.percent, 100)

    def test_bad_goals_are_refused(self) -> None:
        for perakim, minutes in ((0, None), (51, None), (5, 0), (5, 9999)):
            with self.subTest(perakim=perakim), self.assertRaises(ValueError):
                save_goal(self.learner, perakim, minutes)

    @ON
    def test_set_and_clear_from_my_learning(self) -> None:
        self.client.force_login(self.learner)
        response = self.client.post("/accounts/goals/", {"perakim": 8, "minutes": ""})
        self.assertRedirects(response, "/accounts/me/", fetch_redirect_response=False)
        page = self.client.get("/accounts/me/")
        self.assertContains(page, "Weekly goal")
        self.assertContains(page, "0 of 8 perakim this week")
        self.assertNotContains(page, "failed")
        self.client.post("/accounts/goals/", {"clear": "1"})
        self.assertFalse(WeeklyGoal.objects.get().active)
        response = self.client.post("/accounts/goals/", {"perakim": "lots"})
        self.assertRedirects(
            response, "/accounts/me/?goal=invalid", fetch_redirect_response=False
        )
