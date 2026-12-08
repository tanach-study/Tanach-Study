"""Spec 72: groups, the invite link, members' progress and hiding it."""

import datetime

from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.progress.api import (
    GroupMember,
    LearningGroup,
    create_group,
    group_progress,
    join,
    leave,
    mark_learned,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

DAY = datetime.date(2026, 12, 8)
ON = override_settings(GROUPS_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)


class GroupServiceTests(TestCase):
    def setUp(self) -> None:
        self.rav = make_learner("rav")
        self.dina = make_learner("dina")
        self.group = create_group(self.rav, "Shul נביא group", "shul")

    def test_invite_join_and_leave(self) -> None:
        member = join(self.dina, self.group.invite_token)
        self.assertEqual(member.role, "member")
        # Joining twice is the same membership
        self.assertEqual(join(self.dina, self.group.invite_token).pk, member.pk)
        self.assertEqual(self.group.members.count(), 2)
        leave(self.dina, self.group)
        self.assertEqual(self.group.members.count(), 1)

    def test_when_the_owner_leaves_the_next_member_takes_over(self) -> None:
        join(self.dina, self.group.invite_token)
        leave(self.rav, self.group)
        self.group.refresh_from_db()
        self.assertEqual(self.group.owner, self.dina)
        leave(self.dina, self.group)
        self.assertFalse(LearningGroup.objects.exists())

    def test_hidden_members_are_not_shown_or_counted(self) -> None:
        member = join(self.dina, self.group.invite_token)
        recording = make_recording()
        mark_learned(self.dina, recording.pk, DAY, timezone.now())
        mark_learned(self.rav, recording.pk, DAY, timezone.now())
        progress = group_progress(self.group, self.rav, DAY)
        self.assertEqual(progress.total, 2)
        member.hide_progress = True
        member.save()
        progress = group_progress(self.group, self.rav, DAY)
        self.assertEqual([m.name for m in progress.members], ["Rav"])
        self.assertEqual((progress.hidden, progress.total), (1, 1))
        # She still sees her own row
        mine = group_progress(self.group, self.dina, DAY)
        self.assertIn("Dina", [m.name for m in mine.members])

    def test_progress_counts_from_joining(self) -> None:
        recording = make_recording()
        mark_learned(self.dina, recording.pk, DAY, timezone.now())
        join(self.dina, self.group.invite_token)
        progress = group_progress(self.group, self.rav, DAY)
        dina = next(m for m in progress.members if m.name == "Dina")
        self.assertEqual(dina.perakim, 0)


@ON
class GroupPageTests(TestCase):
    def setUp(self) -> None:
        self.rav = make_learner("rav")
        self.dina = make_learner("dina")

    def test_create_invite_join_from_the_pages(self) -> None:
        self.client.force_login(self.rav)
        response = self.client.post(
            "/accounts/groups/new/", {"name": "Shul Navi group", "kind": "shul"}
        )
        group = LearningGroup.objects.get()
        self.assertRedirects(
            response, f"/accounts/groups/{group.pk}/", fetch_redirect_response=False
        )
        page = self.client.get(f"/accounts/groups/{group.pk}/")
        self.assertContains(page, f"/g/{group.invite_token}/")
        self.assertIn("no-store", page["Cache-Control"])

        # The public landing: no personal data, noindex, cacheable
        self.client.logout()
        landing = self.client.get(f"/g/{group.invite_token}/")
        self.assertContains(landing, "Shul Navi group")
        self.assertContains(landing, "noindex")
        self.assertEqual(landing["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("public", landing["Cache-Control"])

        # Joining needs sign-in
        join_url = f"/accounts/groups/join/{group.invite_token}/"
        self.assertEqual(self.client.get(join_url).status_code, 302)
        self.client.force_login(self.dina)
        self.assertContains(self.client.get(join_url), "Join the group")
        self.client.post(join_url)
        self.assertTrue(
            GroupMember.objects.filter(group=group, user=self.dina).exists()
        )

    def test_strangers_and_old_links(self) -> None:
        group = create_group(self.rav, "Chavruta", "chavruta")
        old = group.invite_token
        self.client.force_login(self.dina)
        self.assertEqual(
            self.client.get(f"/accounts/groups/{group.pk}/").status_code, 404
        )
        self.client.force_login(self.rav)
        self.client.post(f"/accounts/groups/{group.pk}/invite/")
        self.client.force_login(self.dina)
        self.assertEqual(
            self.client.get(f"/accounts/groups/join/{old}/").status_code, 404
        )

    def test_only_the_owner_sets_the_goal(self) -> None:
        group = create_group(self.rav, "Shul", "shul")
        join(self.dina, group.invite_token)
        self.client.force_login(self.dina)
        response = self.client.post(
            f"/accounts/groups/{group.pk}/goal/", {"perakim": "100", "label": "x"}
        )
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.rav)
        self.client.post(
            f"/accounts/groups/{group.pk}/goal/",
            {"perakim": "100", "label": "Finish נביאים"},
        )
        group.refresh_from_db()
        self.assertEqual((group.goal_perakim, group.goal_label), (100, "Finish נביאים"))

    def test_hide_and_leave_from_the_page(self) -> None:
        group = create_group(self.rav, "Shul", "shul")
        join(self.dina, group.invite_token)
        self.client.force_login(self.dina)
        self.client.post(f"/accounts/groups/{group.pk}/hide/", {"hide": "1"})
        self.assertTrue(GroupMember.objects.get(user=self.dina).hide_progress)
        self.client.force_login(self.rav)
        self.assertNotContains(
            self.client.get(f"/accounts/groups/{group.pk}/"), "<bdi>Dina</bdi>"
        )
        self.client.force_login(self.dina)
        self.client.post(f"/accounts/groups/{group.pk}/leave/")
        self.assertFalse(GroupMember.objects.filter(user=self.dina).exists())

    @override_settings(GROUPS_ENABLED=False)
    def test_off_by_default(self) -> None:
        group = create_group(self.rav, "Shul", "shul")
        self.client.force_login(self.rav)
        self.assertEqual(self.client.get("/accounts/groups/").status_code, 404)
        self.assertEqual(self.client.get(f"/g/{group.invite_token}/").status_code, 404)
        self.assertNotContains(self.client.get("/accounts/me/"), "/accounts/groups/")
