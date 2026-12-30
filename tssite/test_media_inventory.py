import csv
import datetime
import tempfile
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.media.api import (
    TeamimReading,
    bucket_keys_from_lines,
    build_inventory,
    channel_ids_from_lines,
    storage_key,
    youtube_video_id,
)
from tssite.models import Teacher
from tssite.testing import make_recording

WHEN = datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC)


class HelperTests(SimpleTestCase):
    def test_storage_key_forms_agree(self) -> None:
        a = "archives/Torah/x y.mp3"
        self.assertEqual(storage_key("/archives/Torah/x y.mp3"), a)
        self.assertEqual(
            storage_key("https://cdn.tanachstudy.com/archives/Torah/x%20y.mp3"), a
        )
        self.assertIsNone(storage_key("https://example.com/archives/a.mp3"))
        self.assertIsNone(storage_key(""))

    def test_youtube_ids(self) -> None:
        vid = "dQw4w9WgXcQ"
        for url in (
            f"https://www.youtube.com/watch?v={vid}&t=3",
            f"https://youtu.be/{vid}",
            f"https://www.youtube.com/embed/{vid}",
            f"https://www.youtube-nocookie.com/embed/{vid}",
        ):
            self.assertEqual(youtube_video_id(url), vid, url)
        self.assertIsNone(youtube_video_id("https://vimeo.com/123"))
        self.assertIsNone(youtube_video_id("https://www.youtube.com/@channel"))

    def test_bucket_lines(self) -> None:
        keys = bucket_keys_from_lines(
            ["archives/a.mp3", "2024-01-02 10:00:00  123 archives/b c.mp3", ""]
        )
        self.assertEqual(keys, ["archives/a.mp3", "archives/b c.mp3"])


class InventoryTests(TestCase):
    def setUp(self) -> None:
        self.teacher = Teacher.objects.create(
            title="Rabbi", fname="A", lname="B", short_bio="", long_bio=""
        )
        self.good = make_recording(
            unit="1", teacher=self.teacher, date=WHEN, audio="archives/Torah/a.mp3"
        )
        self.no_teacher = make_recording(
            unit="2", date=WHEN, audio="archives/Torah/b.mp3"
        )
        self.no_both = make_recording(unit="3")
        self.no_both.audio_url = "https://cdn.tanachstudy.com/archives/Torah/c.mp3"
        self.no_both.save()
        self.video = make_recording(unit="4", teacher=self.teacher, date=WHEN)
        self.video.video_url = "https://youtu.be/dQw4w9WgXcQ"
        self.video.save()
        self.video2 = make_recording(unit="5", teacher=self.teacher, date=WHEN)
        self.video2.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        self.video2.save()

    def test_without_media_and_conflicts(self) -> None:
        fake = Teacher.objects.create(
            title="Test", fname="Test", lname="Testing", short_bio="", long_bio=""
        )
        make_recording(unit="8", teacher=fake)
        make_recording(unit="9", teacher=self.teacher, date=WHEN)
        odd = make_recording(unit="10", teacher=self.teacher, audio="archives/a.mp3")
        odd.audio_url = "https://cdn.tanachstudy.com/archives/b.mp3"
        odd.save()
        inv = build_inventory()
        self.assertEqual(inv.without_media, 2)
        self.assertEqual(inv.placeholders, 1)
        self.assertEqual(inv.audio_conflicts, [odd.pk])

    def test_unlabeled(self) -> None:
        inv = build_inventory()
        self.assertEqual(inv.recordings, 5)
        self.assertEqual(inv.recordings_with_mp3, 3)
        found = {u.recording_id: u.missing for u in inv.unlabeled}
        self.assertEqual(
            found,
            {
                self.no_teacher.pk: ("teacher",),
                self.no_both.pk: ("teacher", "date"),
            },
        )
        self.assertIsNone(inv.unused)

    def test_unused(self) -> None:
        inv = build_inventory(
            [
                "archives/Torah/a.mp3",
                "archives/Torah/c.mp3",
                "archives/Torah/orphan.mp3",
                "archives/Torah/cover.jpg",
            ]
        )
        self.assertEqual(inv.bucket_mp3s, 3)
        self.assertEqual(inv.unused, ["archives/Torah/orphan.mp3"])

    def test_missing(self) -> None:
        reading = TeamimReading.objects.create(
            recording=self.good, audio="archives/teamim/gone.mp3"
        )
        elsewhere = make_recording(unit="6", audio="uploads/elsewhere.mp3")
        inv = build_inventory(
            ["archives/Torah/a.mp3", "archives/Torah/c.mp3"], prefix="archives/"
        )
        self.assertEqual(
            [(m.model, m.row_id, m.field, m.key) for m in inv.missing or []],
            [
                ("recording", self.no_teacher.pk, "audio", "archives/Torah/b.mp3"),
                ("teamim", reading.pk, "audio", "archives/teamim/gone.mp3"),
            ],
        )
        # a file outside the listed prefix is not called missing
        self.assertNotIn(elsewhere.pk, [m.row_id for m in inv.missing or []])
        self.assertIsNone(build_inventory().missing)

    def test_list_missing(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write("archives/Torah/a.mp3\narchives/Torah/c.mp3\n")
        out = StringIO()
        call_command("inventory_media", bucket_keys=f.name, which="missing", stdout=out)
        rows = list(csv.reader(StringIO(out.getvalue())))
        self.assertEqual(rows[0], ["model", "row_id", "field", "key", "where"])
        self.assertEqual(
            rows[1][:4],
            ["recording", str(self.no_teacher.pk), "audio", "archives/Torah/b.mp3"],
        )
        with self.assertRaises(CommandError):
            call_command("inventory_media", which="missing", stdout=StringIO())

    @override_settings(AWS_STORAGE_BUCKET_NAME="raw.tanachstudy.com")
    def test_s3_lists_the_cdn_bucket_not_the_upload_bucket(self) -> None:
        with mock.patch(
            "tssite.media.api.list_bucket_keys",
            return_value=["archives/Torah/a.mp3", "archives/Torah/c.mp3"],
        ) as listing:
            out = StringIO()
            call_command("inventory_media", s3=True, which="missing", stdout=out)
        listing.assert_called_once_with("cdn.tanachstudy.com", "archives/")
        self.assertIn("archives/Torah/b.mp3", out.getvalue())

    def test_missing_refuses_another_bucket(self) -> None:
        with (
            mock.patch("tssite.media.api.list_bucket_keys") as listing,
            self.assertRaises(CommandError),
        ):
            call_command(
                "inventory_media",
                s3=True,
                bucket="raw.tanachstudy.com",
                which="missing",
                stdout=StringIO(),
            )
        listing.assert_not_called()

    def test_another_buckets_summary_does_not_count_missing(self) -> None:
        out = StringIO()
        with mock.patch("tssite.media.api.list_bucket_keys", return_value=[]):
            call_command(
                "inventory_media", s3=True, bucket="raw.tanachstudy.com", stdout=out
            )
        self.assertIn("Missing files                  not checked", out.getvalue())

    def test_youtube(self) -> None:
        yt = build_inventory().youtube
        self.assertEqual(yt.youtube_recordings, 2)
        self.assertEqual(yt.distinct_videos, 1)
        self.assertEqual(yt.shared_videos, 1)
        self.assertEqual(yt.youtube_without_audio, 2)

    def test_channel_videos(self) -> None:
        inv = build_inventory(
            channel_video_ids=["dQw4w9WgXcQ", "AAAAAAAAAAA", "BBBBBBBBBBB"]
        )
        yt = inv.youtube
        self.assertEqual(yt.channel_videos, 3)
        self.assertEqual(yt.linked_channel_videos, 1)
        self.assertEqual(yt.unlinked_channel_videos, ["AAAAAAAAAAA", "BBBBBBBBBBB"])
        self.assertEqual(
            channel_ids_from_lines(
                [
                    '{"id": "AAAAAAAAAAA"}',
                    "https://youtu.be/BBBBBBBBBBB",
                    "CCCCCCCCCCC",
                    "",
                ]
            ),
            ["AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"],
        )

    def test_placeholder_teacher_is_unlabeled(self) -> None:
        fake = Teacher.objects.create(
            title="Test", fname="Test", lname="Testing", short_bio="", long_bio=""
        )
        rec = make_recording(unit="9", teacher=fake, date=WHEN, audio="archives/x.mp3")
        found = {u.recording_id: u.missing for u in build_inventory().unlabeled}
        self.assertEqual(found[rec.pk], ("teacher",))

    def test_command(self) -> None:
        out = StringIO()
        call_command("inventory_media", stdout=out)
        self.assertIn("Unlabeled MP3s", out.getvalue())
        self.assertIn("not checked", out.getvalue())
        with self.assertRaises(CommandError):
            call_command("inventory_media", which="unused", stdout=StringIO())
        csv_out = StringIO()
        call_command("inventory_media", which="unlabeled", stdout=csv_out)
        self.assertIn("teacher+date", csv_out.getvalue())

    @override_settings(CDN_BASE_URL="https://cdn.example.org/media")
    def test_cdn_with_path_prefix(self) -> None:
        self.assertEqual(
            storage_key("https://cdn.example.org/media/archives/x.mp3"),
            "archives/x.mp3",
        )
