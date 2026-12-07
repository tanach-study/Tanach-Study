"""Players that cannot play: 'Not yet recorded', 'This recording is being
restored', the placeholder rows, the podcast file sizes and the dead video."""

import datetime
from unittest import mock

from django.test import TestCase, override_settings

from tssite.media.api import Recording, TeamimReading
from tssite.people.api import Teacher
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

NOT_YET = "Not yet recorded"
RESTORING = "This recording is being restored"

# One page per program, built by `make_recording` with these arguments.
PAGES = {
    "tanach": (
        {"division": "neviim_rishonim", "section": "yehoshua", "unit": "1"},
        "/tanach-study/perakim/yehoshua/1/",
    ),
    "torah": (
        {
            "division": "torah",
            "section": "bereshit",
            "unit": "noah",
            "part": "1",
        },
        "/parasha-study/perakim/bereshit/noah/",
    ),
    "mishna": (
        {
            "division": "mishna",
            "segment": "zeraim",
            "section": "peah",
            "unit": "1",
            "part": "6",
        },
        "/mishna-study/perek/zeraim/peah/1/",
    ),
    "talmud": (
        {"division": "talmud", "segment": "moed", "section": "shabbat", "unit": "137"},
        "/talmud-study/dapim/moed/shabbat/137/",
    ),
    "parasha plus": (
        {
            "division": "parasha",
            "segment": "harambam",
            "section": "shemot",
            "unit": "tetzave",
        },
        "/parasha-plus-study/sefarim/harambam/shemot/",
    ),
}


@override_settings(**CDN_STORAGE)
class PlayerStateTests(TestCase):
    def page(self, name: str, **fields: object) -> str:
        arguments, url = PAGES[name]
        make_recording(**arguments, **fields)  # type: ignore[arg-type]  # the table's own arguments
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.content.decode()

    def test_no_media_shows_not_yet_recorded_and_no_player(self) -> None:
        for name in PAGES:
            with self.subTest(program=name):
                body = self.page(name)
                self.assertIn(NOT_YET, body)
                self.assertNotIn("<audio", body)
                self.assertNotIn("speed-selector", body)
                self.assertNotIn(RESTORING, body)

            Recording.objects.all().delete()

    def test_a_broken_file_shows_being_restored_and_no_player(self) -> None:
        for name in PAGES:
            with self.subTest(program=name):
                body = self.page(name, audio="archives/x.mp3", media_status="broken")
                self.assertIn(RESTORING, body)
                self.assertNotIn("<audio", body)
                self.assertNotIn(NOT_YET, body)

            Recording.objects.all().delete()

    def test_a_working_file_plays(self) -> None:
        for status in ("unchecked", "ok"):
            for name in PAGES:
                with self.subTest(program=name, status=status):
                    body = self.page(name, audio="archives/x.mp3", media_status=status)
                    self.assertIn('src="https://cdn.example.com/archives/x.mp3"', body)
                    self.assertNotIn(NOT_YET, body)
                    self.assertNotIn(RESTORING, body)

                Recording.objects.all().delete()

    def test_an_audio_url_is_played_when_there_is_no_uploaded_file(self) -> None:
        body = self.page("tanach", audio_url="https://elsewhere.example/a.mp3")
        self.assertIn('src="https://elsewhere.example/a.mp3"', body)

    def test_a_mishna_with_only_a_video_keeps_its_video_tab(self) -> None:
        body = self.page("mishna", video_url="https://www.youtube.com/embed/abc")
        self.assertIn(NOT_YET, body)
        self.assertIn('data-src="https://www.youtube.com/embed/abc"', body)

    def test_teamim_readings_follow_the_same_rule(self) -> None:
        arguments, url = PAGES["tanach"]
        recording = make_recording(**arguments, audio="archives/x.mp3")  # type: ignore[arg-type]  # the table's own arguments
        reader = Teacher.objects.create(title="Mr.", fname="Max", lname="Tawil")
        TeamimReading.objects.create(
            recording=recording, reader=reader, audio="archives/t-ok.mp3"
        )
        TeamimReading.objects.create(
            recording=recording,
            reader=reader,
            audio="archives/t-gone.mp3",
            media_status="broken",
        )
        body = self.client.get(url).content.decode()
        self.assertIn('src="https://cdn.example.com/archives/t-ok.mp3"', body)
        self.assertNotIn("t-gone.mp3", body)
        self.assertEqual(body.count(RESTORING), 1)


@override_settings(**CDN_STORAGE)
class PlaceholderTests(TestCase):
    def setUp(self) -> None:
        self.tester = Teacher.objects.create(title="Mr.", fname="Test", lname="Testing")
        self.real = Teacher.objects.create(
            title="Rabbi", fname="Harold", lname="Sutton"
        )
        for unit in ("1", "2"):
            make_recording(
                division="mishna",
                segment="kodashim",
                section="zevachim",
                unit=unit,
                part="1",
                teacher=self.tester,
            )
        make_recording(
            division="mishna",
            segment="zeraim",
            section="peah",
            unit="1",
            part="1",
            teacher=self.real,
            audio="archives/peah-1-1.mp3",
        )
        make_recording(  # a real teacher with nothing yet: not a placeholder
            division="mishna",
            segment="zeraim",
            section="peah",
            unit="1",
            part="2",
            teacher=self.real,
        )

    def test_pages_hide_placeholders(self) -> None:
        self.assertEqual(
            self.client.get("/mishna-study/masechet/kodashim/zevachim/").status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/mishna-study/perek/kodashim/zevachim/1/").status_code,
            404,
        )

    def test_the_all_listing_leaves_out_placeholders_only(self) -> None:
        rows = self.client.get("/all").json()
        self.assertEqual(
            sorted((r["section"], r["unit"], r["part"]) for r in rows),
            [("peah", "1", "1"), ("peah", "1", "2")],
        )

    def test_the_all_classes_feed_leaves_out_placeholders_only(self) -> None:
        past = datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC)

        Recording.objects.update(date=past)
        body = self.client.get("/feeds/rss/all").content.decode()
        self.assertEqual(body.count("<item>"), 2)
        self.assertNotIn("Zevachim", body)


@override_settings(**CDN_STORAGE)
class PodcastEnclosureTests(TestCase):
    when = datetime.datetime(2024, 3, 1, tzinfo=datetime.UTC)

    def test_the_enclosure_has_the_real_size_and_dead_files_are_left_out(self) -> None:
        for part, audio, size, status in (
            ("1", "archives/p1.mp3", 4858543, "ok"),
            ("2", "archives/p2.mp3", None, "unchecked"),
            ("3", "archives/p3.mp3", None, "broken"),
        ):
            make_recording(
                division="mishna",
                segment="zeraim",
                section="peah",
                unit="1",
                part=part,
                date=self.when,
                audio=audio,
                audio_bytes=size,
                media_status=status,
            )
        body = self.client.get("/feeds/podcast/mishna-study").content.decode()
        self.assertEqual(body.count("<item>"), 2)
        self.assertIn('length="4858543"', body)
        self.assertIn('length="0"', body)  # not checked yet
        self.assertNotIn("p3.mp3", body)

    def test_the_other_feeds_carry_the_size_too(self) -> None:
        make_recording(
            division="neviim_rishonim",
            unit="1",
            date=self.when,
            audio="archives/y1.mp3",
            audio_bytes=1234,
            media_status="ok",
        )
        make_recording(
            division="talmud",
            segment="moed",
            section="shabbat",
            unit="2",
            date=self.when,
            audio="archives/t2.mp3",
            audio_bytes=5678,
            media_status="ok",
        )
        for url, size in (
            ("/feeds/rss/tanach-study", "1234"),
            ("/feeds/podcast/tanach-study", "1234"),
            ("/feeds/rss/talmud-study", "5678"),
            ("/feeds/rss/all", "1234"),
            ("/feeds/rss/all", "5678"),
        ):
            with self.subTest(url=url, size=size):
                body = self.client.get(url).content.decode()
                self.assertIn(f'length="{size}"', body)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class TodayPageTests(TestCase):
    def test_today_shows_a_notice_instead_of_a_dead_player(self) -> None:
        make_recording(unit="1")  # not recorded
        make_recording(unit="2", audio="archives/y2.mp3", media_status="broken")
        make_recording(unit="3", audio="archives/y3.mp3")
        learner = make_learner()
        self.client.force_login(learner)
        Schedule.objects.create(
            owner=learner,
            name="Nach",
            track="nach",
            start_date=datetime.date(2026, 12, 9),  # a Wednesday
            per_day=3,
            timezone="UTC",
        )
        wednesday = datetime.datetime(2026, 12, 9, 12, tzinfo=datetime.UTC)
        with mock.patch("web.views.today._now", return_value=wednesday):
            body = self.client.get("/accounts/today/").content.decode()
        self.assertEqual(body.count("<audio"), 1)
        self.assertIn(NOT_YET, body)
        self.assertIn(RESTORING, body)


class DeadVideoTests(TestCase):
    def test_the_dead_yona_video_shows_a_notice(self) -> None:
        response = self.client.get("/sefer-study-navi/yona/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This video is being restored")
        self.assertNotContains(response, "pMskRv5K2ks")

    def test_a_live_video_still_embeds(self) -> None:
        response = self.client.get("/sefer-study-navi/ovadia/")
        self.assertContains(response, "youtube.com/embed/5MhG9BGFb5o")
