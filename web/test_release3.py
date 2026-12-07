"""Spec 19: the release 3 tables (one migration for the whole week)."""

import datetime

from django.db import connection
from django.test import TestCase

from tssite.media.api import Video, VideoLink
from tssite.progress.api import LearnerSettings
from tssite.reminders.api import Channel, InboundMessage, OutboundMessage
from tssite.schedules.api import Schedule
from tssite.testing import make_learner, make_recording


class OldCodePathTests(TestCase):
    """The previous release does not know the new columns and keeps inserting
    while a deploy runs."""

    def test_the_previous_release_can_still_insert_a_schedule(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_schedule (id, name, start_date) VALUES (%s, %s, %s)",
                ["1f1e2d3c4b5a69788796a5b4c3d2e1f0", "Old", "2026-01-01"],
            )
        schedule = Schedule.objects.get(name="Old")
        self.assertEqual(schedule.media_pref, "listen")
        self.assertIsNone(schedule.feed_token)

    def test_the_previous_release_can_still_insert_learner_settings(self) -> None:
        user = make_learner()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_learnersettings (user_id, timezone, reminder_enabled,"
                " reminder_time, unsubscribe_token) VALUES (%s, %s, %s, %s, %s)",
                [user.pk, "UTC", False, "07:00", "bb1e2d3c4b5a69788796a5b4c3d2e1f0"],
            )
        settings = LearnerSettings.objects.get(user=user)
        self.assertFalse(settings.whatsapp_enabled)
        self.assertEqual(settings.whatsapp_number, "")
        self.assertEqual(settings.whatsapp_time, datetime.time(7, 30))
        self.assertFalse(settings.weekly_email_enabled)

    def test_a_video_needs_only_a_youtube_id(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_video (youtube_id) VALUES (%s)", ["abc123"]
            )
        video = Video.objects.get(youtube_id="abc123")
        self.assertTrue(video.embeddable)
        self.assertEqual(video.playlist_ids, [])


class VideoTests(TestCase):
    def test_hebrew_titles_are_stored_as_given(self) -> None:
        video = Video.objects.create(youtube_id="x1", title="פרק א׳ בשופטים")
        video.refresh_from_db()
        self.assertEqual(video.title, "פרק א׳ בשופטים")

    def test_a_link_starts_as_a_suggestion(self) -> None:
        unit = make_recording().part.unit
        video = Video.objects.create(youtube_id="x2", playlist_ids=["PL1", "PL2"])
        link = VideoLink.objects.create(video=video, unit=unit)
        self.assertEqual(link.status, VideoLink.Status.SUGGESTED)
        self.assertEqual(link.kind, VideoLink.Kind.PEREK)
        video.refresh_from_db()
        self.assertEqual(video.playlist_ids, ["PL1", "PL2"])

    def test_deleting_a_video_deletes_its_links(self) -> None:
        unit = make_recording().part.unit
        video = Video.objects.create(youtube_id="x3")
        VideoLink.objects.create(video=video, unit=unit)
        video.delete()
        self.assertEqual(VideoLink.objects.count(), 0)


class DeletionTests(TestCase):
    def test_deleting_a_learner_removes_outbound_and_empties_inbound(self) -> None:
        user = make_learner()
        other = make_learner("other")
        OutboundMessage.objects.create(user=user, channel=Channel.EMAIL)
        OutboundMessage.objects.create(user=other, channel=Channel.EMAIL)
        InboundMessage.objects.create(
            channel=Channel.WHATSAPP, user=user, body="done, thanks"
        )
        InboundMessage.objects.create(
            channel=Channel.WHATSAPP, user=other, body="keep me"
        )
        user.delete()
        self.assertEqual(OutboundMessage.objects.count(), 1)
        self.assertEqual(InboundMessage.objects.count(), 2)
        gone = InboundMessage.objects.get(user__isnull=True)
        self.assertEqual(gone.body, "")
        self.assertEqual(InboundMessage.objects.get(user=other).body, "keep me")
