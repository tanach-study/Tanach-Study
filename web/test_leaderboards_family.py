"""Spec 72, the D-21 parts: opt-in leaderboards and family mode."""

import datetime

from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.progress.api import (
    ChildLearned,
    GroupError,
    GroupMember,
    add_child,
    create_group,
    join,
    leaderboard,
    mark_learned,
    membership,
    set_leaderboard,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

DAY = datetime.date(2026, 12, 8)
ON = override_settings(
    GROUPS_ENABLED=True,
    GROUP_LEADERBOARDS_ENABLED=True,
    FAMILY_MODE_ENABLED=True,
    **GOOGLE_ON,
    **CDN_STORAGE,
)


class LeaderboardTests(TestCase):
    def setUp(self) -> None:
        self.rav = make_learner("rav")
        self.dina = make_learner("dina")
        self.group = create_group(self.rav, "Shul", "shul")
        self.member = join(self.dina, self.group.invite_token)
        recording = make_recording()
        now = timezone.now()
        mark_learned(self.dina, recording.pk, DAY, now)
        mark_learned(self.dina, recording.pk, DAY, now)
        mark_learned(self.rav, recording.pk, DAY, now)

    def test_hidden_unless_the_owner_opts_in(self) -> None:
        self.assertIsNone(leaderboard(self.group, self.rav, DAY))
        set_leaderboard(self.group, True)
        board = leaderboard(self.group, self.rav, DAY)
        assert board is not None
        self.assertEqual([(s.rank, s.name) for s in board], [(1, "Dina"), (2, "Rav")])

    def test_members_who_hide_are_not_ranked_even_to_themselves(self) -> None:
        set_leaderboard(self.group, True)
        self.member.hide_progress = True
        self.member.save()
        board = leaderboard(self.group, self.dina, DAY)
        assert board is not None
        self.assertEqual([s.name for s in board], ["Rav"])

    @ON
    def test_the_owner_turns_it_on_from_the_page(self) -> None:
        self.client.force_login(self.dina)
        self.assertEqual(
            self.client.post(
                f"/accounts/groups/{self.group.pk}/leaderboard/", {"on": "1"}
            ).status_code,
            403,
        )
        self.client.force_login(self.rav)
        page = self.client.get(f"/accounts/groups/{self.group.pk}/")
        self.assertNotContains(page, "This week's leaderboard")
        self.client.post(f"/accounts/groups/{self.group.pk}/leaderboard/", {"on": "1"})
        page = self.client.get(f"/accounts/groups/{self.group.pk}/")
        self.assertContains(page, "This week's leaderboard")

    @override_settings(GROUPS_ENABLED=True, **GOOGLE_ON)
    def test_off_without_the_setting(self) -> None:
        set_leaderboard(self.group, True)
        self.client.force_login(self.rav)
        page = self.client.get(f"/accounts/groups/{self.group.pk}/")
        self.assertNotContains(page, "This week's leaderboard")
        self.assertEqual(
            self.client.post(
                f"/accounts/groups/{self.group.pk}/leaderboard/", {"on": "1"}
            ).status_code,
            404,
        )


@ON
class FamilyTests(TestCase):
    def setUp(self) -> None:
        self.abba = make_learner("abba")
        self.family = create_group(self.abba, "The Cohens", "family")
        make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="1"
        )

    def test_children_need_a_family_group_and_a_name(self) -> None:
        shul = create_group(self.abba, "Shul", "shul")
        member = membership(self.abba, shul.pk)
        assert member is not None
        with self.assertRaises(GroupError):
            add_child(member, "Moshe")
        parent = membership(self.abba, self.family.pk)
        assert parent is not None
        self.assertEqual(parent.role, "parent")
        add_child(parent, "Moshe")
        with self.assertRaises(GroupError):
            add_child(parent, "Moshe")
        with self.assertRaises(GroupError):
            add_child(parent, "  ")

    def test_a_parent_marks_a_childs_perek(self) -> None:
        self.client.force_login(self.abba)
        base = f"/accounts/groups/{self.family.pk}"
        self.client.post(f"{base}/children/", {"name": "Rivka"})
        child = GroupMember.objects.get(role="child")
        self.assertEqual((child.user, child.display_name), (self.abba, "Rivka"))
        self.client.post(
            f"{base}/children/{child.pk}/learned/", {"sefer": "ruth", "perek": "1"}
        )
        self.assertEqual(ChildLearned.objects.get().member, child)
        page = self.client.get(f"{base}/")
        self.assertContains(page, "Rivka")
        self.assertContains(page, "Lately: Ruth 1")
        # A perek we do not have
        response = self.client.post(
            f"{base}/children/{child.pk}/learned/", {"sefer": "ruth", "perek": "99"}
        )
        self.assertEqual(response["Location"], f"{base}/?family=perek")

    def test_another_parent_cannot_touch_my_children(self) -> None:
        parent = membership(self.abba, self.family.pk)
        assert parent is not None
        child = add_child(parent, "Moshe")
        ima = make_learner("ima")
        join(ima, self.family.invite_token)
        self.client.force_login(ima)
        base = f"/accounts/groups/{self.family.pk}"
        response = self.client.post(f"{base}/children/{child.pk}/remove/")
        self.assertEqual(response.status_code, 404)
        self.assertTrue(GroupMember.objects.filter(pk=child.pk).exists())

    def test_deleting_the_parent_removes_the_children(self) -> None:
        parent = membership(self.abba, self.family.pk)
        assert parent is not None
        add_child(parent, "Moshe")
        self.abba.delete()
        self.assertFalse(GroupMember.objects.exists())
