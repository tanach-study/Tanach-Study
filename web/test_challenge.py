"""Spec 74's 'Take the challenge': levels by section, badges awarded once, group
challenges (ranked only when opted in, hidden members left out)."""

import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.library.api import Book
from tssite.progress.api import (
    Badge,
    FakeScorer,
    GroupMember,
    ReadingAttempt,
    award_badges,
    create_group,
    group_challenge,
    join,
    levels_for,
    section_of,
    seed_challenge_levels,
    set_leaderboard,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

ON = override_settings(
    CHALLENGE_ENABLED=True,
    READING_PRACTICE_ENABLED=True,
    GROUPS_ENABLED=True,
    **GOOGLE_ON,
    **CDN_STORAGE,
)


def torah_book() -> Book:
    book = make_recording(
        division="torah", section="bereshit", section_title="Bereshit", unit="1"
    ).part.unit.book
    assert isinstance(book, Book)
    return book


def read(user: User, book: Book, score: int, verses: int = 1) -> ReadingAttempt:
    return ReadingAttempt.objects.create(
        user=user,
        book=book,
        chapter=1,
        verse_start=1,
        verse_end=verses,
        score=score,
    )


class LevelsAndBadgesTests(TestCase):
    def setUp(self) -> None:
        call_command("seed_challenge_levels", stdout=mock.Mock())
        self.user = make_learner()
        self.torah = torah_book()

    def test_sections(self) -> None:
        self.assertEqual(section_of("bereshit"), "torah")
        self.assertEqual(section_of("yeshayahu"), "haftara")
        self.assertEqual(section_of("tehillim"), "tehillim")
        self.assertEqual(section_of("mishlei"), "other")

    def test_seeding_twice_is_harmless(self) -> None:
        self.assertEqual(seed_challenge_levels(), 0)
        levels = [lv.slug for lv in levels_for(self.user)]
        self.assertEqual(
            levels[:4],
            ["first-steps", "torah-reader", "haftara-reader", "tehillim-singer"],
        )

    def test_levels_count_their_section_and_score(self) -> None:
        read(self.user, self.torah, 75)
        read(self.user, self.torah, 60)
        levels = {lv.slug: lv for lv in levels_for(self.user)}
        self.assertTrue(levels["first-steps"].passed)
        self.assertEqual(levels["torah-reader"].done, 1)
        self.assertEqual(levels["haftara-reader"].done, 0)

    def test_badges_are_awarded_once(self) -> None:
        read(self.user, self.torah, 92, verses=3)
        first = award_badges(self.user)
        self.assertIn("First aliyah", first)
        self.assertIn("First reading", first)
        self.assertIn("Sweet voice", first)
        self.assertIn("First steps", first)
        read(self.user, self.torah, 95, verses=3)
        self.assertEqual(award_badges(self.user), [])
        self.assertEqual(
            Badge.objects.filter(user=self.user, slug="first-aliyah").count(), 1
        )

    def test_five_days(self) -> None:
        for days in range(5):
            attempt = read(self.user, self.torah, 70)
            ReadingAttempt.objects.filter(pk=attempt.pk).update(
                created_at=timezone.now() - datetime.timedelta(days=days)
            )
        self.assertIn("Five days of practice", award_badges(self.user))


@ON
class ChallengeViewsTests(TestCase):
    def setUp(self) -> None:
        seed_challenge_levels()
        self.torah = torah_book()
        self.dina = make_learner()
        self.client.force_login(self.dina)

    def test_an_attempt_reports_new_badges(self) -> None:
        with (
            mock.patch("web.views.practice._scorer", return_value=FakeScorer()),
            mock.patch("web.views.practice._store", return_value=None),
        ):
            response = self.client.post(
                "/accounts/practice/attempt/",
                {
                    "sefer": "bereshit",
                    "perek": "1",
                    "verse_start": "1",
                    "verse_end": "3",
                    "audio": SimpleUploadedFile(
                        "r.webm", b"x" * 50, content_type="audio/webm"
                    ),
                },
            )
        self.assertIn("First aliyah", response.json()["badges"])

    def test_page_and_group_challenge(self) -> None:
        group = create_group(self.dina, "Our class", "class")
        avi = make_learner("avi")
        sara = make_learner("sara")
        join(avi, group.invite_token)
        join(sara, group.invite_token)
        GroupMember.objects.filter(user=sara).update(hide_progress=True)
        read(avi, self.torah, 80)
        read(avi, self.torah, 80)
        read(sara, self.torah, 80)
        read(self.dina, self.torah, 80)
        today = timezone.now().date()
        plain = group_challenge(group, self.dina, today)
        self.assertFalse(plain.ranked)
        self.assertEqual(plain.hidden, 1)
        self.assertEqual(sorted(r.tries for r in plain.rows), [1, 2])
        self.assertTrue(all(r.rank is None for r in plain.rows))
        set_leaderboard(group, True)
        ranked = group_challenge(group, self.dina, today)
        self.assertEqual([(r.rank, r.tries) for r in ranked.rows], [(1, 2), (2, 1)])
        page = self.client.get("/accounts/challenge/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page["Cache-Control"])
        self.assertContains(page, "Our class: practice this week")
        self.assertContains(page, "Torah reader")
        self.assertNotContains(page, "sara")

    @override_settings(CHALLENGE_ENABLED=False)
    def test_off_by_default(self) -> None:
        self.assertEqual(self.client.get("/accounts/challenge/").status_code, 404)
