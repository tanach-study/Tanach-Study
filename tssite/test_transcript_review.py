"""The transcript review screen (spec 47, second half; Track B 04): who may
edit and publish, what saving checks, and the staff pages."""

import json

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse

from tssite.media.api import Recording
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording
from tssite.transcripts import review
from tssite.transcripts.api import (
    Transcript,
    TranscriptSegment,
    TranscriptStatus,
    published_segments,
    search_transcripts,
)


def recording() -> Recording:
    teacher = Teacher.objects.create(title="Rabbi", fname="Joey", lname="Mizrachi")
    return make_recording(
        section="shofetim",
        section_title="Shofetim",
        unit="6",
        teacher=teacher,
        audio="archives/Neviim Rishonim/Shofetim/shofetim-6.mp3",
    )


def draft(rec: Recording, status: str = TranscriptStatus.MACHINE) -> Transcript:
    transcript = Transcript.objects.create(recording=rec, status=status)
    for i, (start, end, text) in enumerate(
        [(0, 4000, "פרק ו פסוק יא"), (4000, 9000, "Gideon is threshing wheat")]
    ):
        TranscriptSegment.objects.create(
            transcript=transcript, index=i, start_ms=start, end_ms=end, text=text
        )
    return transcript


def line(start: int, end: int, text: str, **extra: str) -> dict[str, object]:
    return {"start_ms": start, "end_ms": end, "text": text, **extra}


class People(TestCase):
    def setUp(self) -> None:
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.reviewer = User.objects.create_user("rav", is_staff=True)
        self.reviewer.groups.add(review.ensure_reviewers_group())
        self.boss = User.objects.create_superuser("joey", "j@example.invalid", "x")
        self.visitor = User.objects.create_user("visitor")
        self.transcript = draft(recording())


class RuleTests(People):
    def test_who_may_publish_and_edit(self) -> None:
        self.assertFalse(review.can_publish(self.staff))
        self.assertTrue(review.can_publish(self.reviewer))
        self.assertTrue(review.can_publish(self.boss))
        self.assertFalse(review.can_publish(self.visitor))
        self.assertFalse(review.can_publish(None))
        self.assertTrue(review.can_edit(self.staff, self.transcript))
        self.assertFalse(review.can_edit(self.visitor, self.transcript))
        self.transcript.status = TranscriptStatus.PUBLISHED
        self.assertFalse(review.can_edit(self.staff, self.transcript))
        self.assertTrue(review.can_edit(self.reviewer, self.transcript))

    def test_an_inactive_reviewer_cannot_publish(self) -> None:
        self.reviewer.is_active = False
        self.assertFalse(review.can_publish(self.reviewer))

    def test_parse_cleans_and_checks_lines(self) -> None:
        lines = review.parse_lines(
            [line(0, 1000, "  ויהי \n "), line(1000, 2000, "So", verse_ref="6:11-12")]
        )
        self.assertEqual([x.text for x in lines], ["ויהי", "So"])
        bad = {
            "a transcript needs at least one line": [],
            "line 1 is empty": [line(0, 1, "  ")],
            "line 1 ends before it starts": [line(5, 5, "x")],
            "line 2 starts before line 1": [line(5, 9, "x"), line(4, 9, "y")],
            'pasuk "chapter 6"': [line(0, 9, "x", verse_ref="chapter 6")],
            "line data": [{"start_ms": -1, "end_ms": 2, "text": "x"}],
        }
        for message, raw in bad.items():
            with (
                self.subTest(message),
                self.assertRaisesMessage(review.ReviewError, message),
            ):
                review.parse_lines(raw)
        with self.assertRaises(review.ReviewError):
            review.parse_lines([{**line(0, 9, "x"), "extra": 1}])
        with self.assertRaises(review.ReviewError):
            review.parse_lines("nope")

    def test_saving_replaces_the_lines_and_moves_a_draft_to_review(self) -> None:
        seen = review.version(self.transcript)
        saved = review.save_lines(
            self.transcript,
            review.parse_lines(
                [
                    line(0, 4000, "פרק ו, פסוק יא", verse_ref="6:11"),
                    line(4000, 6000, "Gideon is threshing"),
                    line(
                        6000, 9000, "wheat in the winepress", speaker="Rabbi Mizrachi"
                    ),
                ]
            ),
            self.staff,
            seen,
        )
        self.assertEqual(saved.status, TranscriptStatus.IN_REVIEW)
        rows = list(saved.segments.order_by("index"))
        self.assertEqual([r.index for r in rows], [0, 1, 2])
        self.assertEqual(rows[0].verse_ref, "6:11")
        self.assertEqual(rows[0].language, "he")
        self.assertEqual(rows[2].search_text, "wheat in the winepress")
        self.assertEqual(rows[2].speaker, "Rabbi Mizrachi")
        self.assertEqual(saved.language_mix, "en+he")
        self.assertIsNone(published_segments(saved.recording_id))

    def test_a_stale_editor_cannot_overwrite(self) -> None:
        review.save_lines(
            self.transcript, review.parse_lines([line(0, 9, "x")]), self.staff, ""
        )
        with self.assertRaises(review.Conflict):
            review.save_lines(
                self.transcript,
                review.parse_lines([line(0, 9, "y")]),
                self.staff,
                "2000-01-01T00:00:00+00:00",
            )

    def test_publish_and_unpublish(self) -> None:
        with self.assertRaises(review.NotAllowed):
            review.publish(self.transcript, self.staff)
        review.publish(self.transcript, self.reviewer)
        self.transcript.refresh_from_db()
        self.assertEqual(self.transcript.status, TranscriptStatus.PUBLISHED)
        self.assertEqual(self.transcript.reviewed_by, self.reviewer)
        self.assertIsNotNone(self.transcript.reviewed_at)
        self.assertEqual(len(published_segments(self.transcript.recording_id) or []), 2)
        hits = search_transcripts("threshing", include_drafts=False)
        self.assertEqual([h.recording_id for h in hits], [self.transcript.recording_id])
        with self.assertRaises(review.NotAllowed):
            review.save_lines(
                self.transcript, review.parse_lines([line(0, 9, "x")]), self.staff, ""
            )
        review.unpublish(self.transcript, self.boss)
        self.transcript.refresh_from_db()
        self.assertEqual(self.transcript.status, TranscriptStatus.IN_REVIEW)
        self.assertIsNone(self.transcript.reviewed_by)

    def test_an_empty_transcript_cannot_be_published(self) -> None:
        self.transcript.segments.all().delete()
        with self.assertRaises(review.ReviewError):
            review.publish(self.transcript, self.boss)

    def test_the_queue_filters_and_counts(self) -> None:
        self.assertEqual(list(review.review_queue("machine")), [self.transcript])
        self.assertEqual(list(review.review_queue("published")), [])
        self.assertEqual(list(review.review_queue("", "yehoshua")), [])
        self.assertEqual(
            review.line_counts([self.transcript.pk]), {self.transcript.pk: 2}
        )


@override_settings(TRANSCRIPT_REVIEW_ENABLED=True, **CDN_STORAGE)
class ScreenTests(People):
    def url(self, name: str = "transcript_review", *args: object) -> str:
        if name == "transcript_review_list":
            return reverse(f"admin:{name}")
        return reverse(f"admin:{name}", args=[self.transcript.recording_id, *args])

    def test_off_by_default(self) -> None:
        self.client.force_login(self.boss)
        with self.settings(TRANSCRIPT_REVIEW_ENABLED=False):
            self.assertEqual(self.client.get(self.url()).status_code, 404)
            self.assertEqual(
                self.client.get(self.url("transcript_review_list")).status_code, 404
            )
            changelist = self.client.get(reverse("admin:tssite_transcript_changelist"))
            self.assertNotContains(changelist, self.url("transcript_review_list"))

    def test_visitors_are_sent_to_sign_in_and_non_staff_refused(self) -> None:
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])
        self.client.force_login(self.visitor)
        self.assertEqual(self.client.get(self.url()).status_code, 302)

    def test_the_list_and_the_screen(self) -> None:
        self.client.force_login(self.staff)
        listing = self.client.get(self.url("transcript_review_list"))
        self.assertContains(listing, ["Shofetim", "6"][0])
        self.assertContains(listing, self.url())
        self.assertContains(listing, "Transcript reviewers")
        screen = self.client.get(self.url())
        self.assertEqual(screen.status_code, 200)
        self.assertIn("no-cache", screen["Cache-Control"])
        self.assertContains(screen, "transcript-review.js")
        self.assertContains(screen, 'id="trv-data"')
        self.assertContains(screen, "Gideon is threshing wheat")
        self.assertContains(screen, "shofetim-6.mp3")
        self.assertNotContains(screen, ">Publish</button>")

    def test_the_screen_offers_publish_to_a_reviewer(self) -> None:
        self.client.force_login(self.reviewer)
        self.assertContains(self.client.get(self.url()), ">Publish</button>")
        self.client.force_login(self.boss)
        changelist = self.client.get(reverse("admin:tssite_transcript_changelist"))
        self.assertContains(changelist, self.url("transcript_review_list"))

    def post_lines(self, body: object) -> tuple[int, dict[str, object]]:
        response = self.client.post(
            self.url("transcript_review_save"),
            data=json.dumps(body),
            content_type="application/json",
        )
        return response.status_code, response.json()

    def test_saving_from_the_screen(self) -> None:
        self.client.force_login(self.staff)
        status, body = self.post_lines(
            {
                "version": review.version(self.transcript),
                "lines": [line(0, 9000, "פרק ו פסוק יא. Gideon is threshing wheat")],
            }
        )
        self.assertEqual(status, 200, body)
        self.assertEqual((body["status"], body["lines"]), ("in_review", 1))
        self.assertEqual(self.transcript.segments.count(), 1)
        status, body = self.post_lines({"version": "old", "lines": [line(0, 9, "x")]})
        self.assertEqual(status, 409)
        status, body = self.post_lines({"lines": [line(9, 1, "x")]})
        self.assertEqual(status, 400)
        self.assertIn("ends before", str(body["error"]))
        status, body = self.post_lines(["not", "an", "object"])
        self.assertEqual(status, 400)
        self.assertEqual(
            self.client.get(self.url("transcript_review_save")).status_code, 405
        )

    def test_staff_cannot_change_a_published_transcript(self) -> None:
        review.publish(self.transcript, self.boss)
        self.client.force_login(self.staff)
        status, _ = self.post_lines({"lines": [line(0, 9, "x")]})
        self.assertEqual(status, 403)
        self.assertContains(self.client.get(self.url()), "Only a transcript reviewer")

    def test_publish_and_unpublish_buttons(self) -> None:
        self.client.force_login(self.staff)
        response = self.client.post(self.url("transcript_review_decide", "publish"))
        self.assertRedirects(response, self.url(), fetch_redirect_response=False)
        self.transcript.refresh_from_db()
        self.assertEqual(self.transcript.status, TranscriptStatus.MACHINE)
        self.client.force_login(self.reviewer)
        self.client.post(self.url("transcript_review_decide", "publish"))
        self.transcript.refresh_from_db()
        self.assertEqual(self.transcript.status, TranscriptStatus.PUBLISHED)
        self.client.post(self.url("transcript_review_decide", "unpublish"))
        self.transcript.refresh_from_db()
        self.assertEqual(self.transcript.status, TranscriptStatus.IN_REVIEW)
        self.assertEqual(
            self.client.post(
                self.url("transcript_review_decide", "delete")
            ).status_code,
            404,
        )

    def test_a_missing_transcript_is_404(self) -> None:
        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.get(
                reverse("admin:transcript_review", args=[999_999])
            ).status_code,
            404,
        )

    def test_the_group_is_the_one_named_in_the_docs(self) -> None:
        self.assertTrue(Group.objects.filter(name="Transcript reviewers").exists())
