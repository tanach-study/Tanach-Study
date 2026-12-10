"""Spec 20: the YouTube catalog, the title rules and the suggestions."""

import datetime
import json
import re
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.admin.sites import site as admin_site
from django.core.management import CommandError, call_command
from django.http import HttpRequest
from django.test import RequestFactory, TestCase, override_settings

from tssite.admin import VideoLinkAdmin
from tssite.management.commands.sync_youtube import auto_confirm_allowed
from tssite.media.api import (
    PLAYLISTS,
    ApiSource,
    ExportSource,
    RemoteVideo,
    TitleSuggester,
    Video,
    VideoLink,
    confirmed_videos,
    estimate_quota,
    link_known_recordings,
    map_videos,
    parse_title,
    suggest_links,
    sync_videos,
    youtube_id_of,
)
from tssite.media.video_mapping import hebrew_number, normalize
from tssite.media.youtube import parse_duration
from tssite.testing import make_learner, make_recording

SAMPLE = Path(__file__).parent / "media" / "data" / "youtube_sample.json"
MISHNA_TITLE = re.compile(r"^(?P<name>[A-Za-z' ]+?) (?P<perek>\d+) ?: ?(?P<mishna>\d+)")


def sample() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = json.loads(SAMPLE.read_text(encoding="utf-8"))
    return rows


def remote_sample() -> list[RemoteVideo]:
    return [
        RemoteVideo(str(row["id"]), str(row["title"]), channel="Tanach Study")
        for row in sample()
    ]


def make_mishna_library() -> None:
    """A unit for every masechet and perek the sample's Mishna titles name."""
    for row in sample():
        title = str(row["title"])
        match = MISHNA_TITLE.search(title)
        if match and "Mishna Study" in title:
            name = match["name"]
            if name == "Kilayin":
                name = "Kilayim"
            make_recording(
                division="mishna",
                segment="zeraim",
                section=name.lower().replace(" ", "-"),
                section_title=name,
                unit=match["perek"],
                part=match["mishna"],
            )


class TitleRuleTests(TestCase):
    def test_a_mishna_study_title_names_masechet_perek_and_mishna(self) -> None:
        reference = parse_title(
            'Shekalim 5:2 "Seven Trustees & Three Treasurers" | Jesse Salem | Mishna Study'
        )
        assert reference is not None
        self.assertEqual(
            (reference.kind, reference.name, reference.perek, reference.mishna),
            ("mishna", "Shekalim", 5, 2),
        )
        self.assertTrue(reference.certain)

    def test_another_teacher_is_a_guess_not_a_certainty(self) -> None:
        reference = parse_title("Rabbi David Tawil - Shevuot 3:6 - Oaths on Misvot")
        assert reference is not None
        self.assertEqual(
            (reference.name, reference.perek, reference.mishna), ("Shevuot", 3, 6)
        )
        self.assertFalse(reference.certain)

    def test_a_parasha_part_is_certain_and_a_haftara_is_not(self) -> None:
        part = parse_title("Parashat Shemot Part 3")
        assert part is not None
        self.assertEqual(
            (part.kind, part.name, part.part, part.certain),
            ("parasha", "Shemot", 3, True),
        )
        plus = parse_title("Rabbi Yitzchak Etshalom - Haftara - Bo")
        assert plus is not None
        self.assertEqual((plus.kind, plus.name, plus.certain), ("parasha", "Bo", False))

    def test_a_daf_yomi_title_is_a_daf(self) -> None:
        reference = parse_title("Arachin 2 | Daf Yomi")
        assert reference is not None
        self.assertEqual(
            (reference.kind, reference.name, reference.perek), ("daf", "Arachin", 2)
        )

    def test_a_plain_title_has_no_reference(self) -> None:
        self.assertIsNone(parse_title("Welcome to Tanach Study"))

    def test_names_compare_without_spelling_noise(self) -> None:
        self.assertEqual(normalize("Sukkah"), normalize("sukka"))
        self.assertEqual(normalize("Rosh Hashanah"), normalize("rosh-hashana"))
        self.assertEqual(normalize("Bikkurim"), normalize("bikurim"))
        self.assertEqual(normalize("Makkot"), normalize("makkot"))
        self.assertEqual(normalize("שופטים"), normalize("שׁוֹפְטִים"))
        self.assertEqual(normalize("ארץ"), normalize("ארצ"))

    def test_hebrew_numerals(self) -> None:
        self.assertEqual(hebrew_number("ו"), 6)
        self.assertEqual(hebrew_number("ו׳"), 6)
        self.assertEqual(hebrew_number("ט״ו"), 15)
        self.assertEqual(hebrew_number("קמ"), 140)
        self.assertIsNone(hebrew_number("abc"))

    def test_durations(self) -> None:
        self.assertEqual(parse_duration("PT1H2M3S"), 3723)
        self.assertEqual(parse_duration("PT45S"), 45)
        self.assertEqual(parse_duration("PT10M"), 600)
        self.assertIsNone(parse_duration("garbage"))

    def test_youtube_ids(self) -> None:
        self.assertEqual(
            youtube_id_of("https://www.youtube.com/watch?v=qB56ag_Xra0"), "qB56ag_Xra0"
        )
        self.assertEqual(
            youtube_id_of("https://www.youtube.com/embed/qB56ag_Xra0?x=1"),
            "qB56ag_Xra0",
        )
        self.assertEqual(youtube_id_of("https://youtu.be/qB56ag_Xra0"), "qB56ag_Xra0")
        self.assertEqual(youtube_id_of("https://example.com/"), "")


class MappingTests(TestCase):
    def setUp(self) -> None:
        make_mishna_library()
        for item in remote_sample():
            Video.objects.create(
                youtube_id=item.youtube_id, title=item.title, channel=item.channel
            )

    def test_the_sample_has_fifty_or_so_videos(self) -> None:
        self.assertGreaterEqual(len(sample()), 40)

    def test_mishna_study_titles_are_confirmed_by_rule(self) -> None:
        report = map_videos(Video.objects.all())
        studied = [
            r
            for r in sample()
            if "Mishna Study" in str(r["title"])
            and MISHNA_TITLE.search(str(r["title"]))
        ]
        confirmed = VideoLink.objects.filter(
            status=VideoLink.Status.CONFIRMED, kind="mishna"
        )
        self.assertEqual(confirmed.count(), len(studied))
        self.assertEqual(report.confirmed, len(studied))
        link = confirmed.get(video__youtube_id=studied[0]["id"])
        self.assertEqual(link.suggested_by, VideoLink.SuggestedBy.TITLE_RULE)
        self.assertIsNotNone(link.part)  # the mishna itself, when the library has it

    def test_the_kilayin_spelling_and_a_space_before_the_colon_are_read(self) -> None:
        map_videos(Video.objects.all())
        for fragment in ("Kilayin 2:5", "Kilayim 2 :4"):
            video = Video.objects.get(title__startswith=fragment)
            self.assertTrue(
                video.links.filter(
                    status="confirmed", unit__book__slug="kilayim"
                ).exists(),
                fragment,
            )

    def test_another_teachers_mishna_video_is_only_suggested(self) -> None:
        map_videos(Video.objects.all())
        tawil = Video.objects.filter(title__startswith="Rabbi David Tawil")
        self.assertEqual(tawil.count(), 2)
        for video in tawil:
            self.assertFalse(video.links.filter(status="confirmed").exists())

    def test_a_title_with_no_unit_in_the_library_makes_no_link(self) -> None:
        video = Video.objects.create(
            youtube_id="nolib", title='Peah 1:2 "x" | Jesse Salem | Mishna Study'
        )
        report = map_videos([video])
        self.assertEqual(report.unresolved, 1)
        self.assertEqual(video.links.count(), 0)

    def test_running_it_twice_makes_no_second_link(self) -> None:
        map_videos(Video.objects.all())
        before = VideoLink.objects.count()
        again = map_videos(Video.objects.all())
        self.assertEqual(VideoLink.objects.count(), before)
        self.assertEqual(again.confirmed + again.suggested, 0)

    def test_pausing_for_shabbat_makes_every_link_a_suggestion(self) -> None:
        map_videos(Video.objects.all(), auto_confirm=False)
        self.assertFalse(VideoLink.objects.filter(status="confirmed").exists())
        self.assertTrue(VideoLink.objects.filter(status="suggested").exists())

    def test_a_video_in_an_event_playlist_is_an_event(self) -> None:
        playlist = next(p for p in PLAYLISTS if "Celebration" in p.title)
        video = Video.objects.create(
            youtube_id="evt1",
            title="Welcome and thanks",
            playlist_ids=[playlist.playlist_id],
        )
        map_videos([video])
        link = video.links.get()
        self.assertEqual(
            (link.kind, link.status, link.unit), ("event", "confirmed", None)
        )

    def test_a_rejected_link_is_not_suggested_again(self) -> None:
        make_recording(section="shofetim", section_title="Shofetim", unit="6")
        video = Video.objects.create(
            youtube_id="nach1", title="Rabbi X - Shoftim 6: Gideon"
        )
        suggest_links([video], TitleSuggester())
        link = video.links.get()
        link.status = VideoLink.Status.REJECTED
        link.save()
        suggest_links(Video.objects.filter(pk=video.pk), TitleSuggester())
        self.assertEqual(video.links.count(), 1)
        self.assertEqual(video.links.get().status, "rejected")


class KnownRecordingTests(TestCase):
    def test_a_recording_with_a_youtube_link_becomes_a_confirmed_video_link(
        self,
    ) -> None:
        recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )
        recording.video_url = "https://www.youtube.com/watch?v=abcDEF12345"
        recording.save()
        report = link_known_recordings()
        self.assertEqual(report.confirmed, 1)
        link = VideoLink.objects.get()
        self.assertEqual(link.video.youtube_id, "abcDEF12345")
        self.assertEqual(link.status, "confirmed")
        self.assertEqual(link.unit_id, recording.part.unit_id)
        self.assertEqual(link_known_recordings().skipped, 1)
        self.assertEqual(VideoLink.objects.count(), 1)

    def test_other_video_hosts_are_left_alone(self) -> None:
        recording = make_recording()
        recording.video_url = "https://vimeo.com/123456"
        recording.save()
        self.assertEqual(link_known_recordings().confirmed, 0)


class SuggestionTests(TestCase):
    def test_english_and_hebrew_titles_point_at_the_same_perek(self) -> None:
        make_recording(section="shofetim", section_title="Shofetim", unit="6")
        english = Video.objects.create(
            youtube_id="e1", title='Rabbi X | "Shoftim 6, Gideon"'
        )
        hebrew = Video.objects.create(
            youtube_id="h1", title="שיעור על שופטים ו׳ - גדעון"
        )
        suggest_links([english, hebrew], TitleSuggester())
        for video in (english, hebrew):
            link = video.links.get()
            self.assertEqual(link.status, "suggested", video.title)
            assert link.unit is not None
            self.assertEqual(link.unit.slug, "6")
            self.assertEqual(link.unit.book.slug, "shofetim")
        self.assertEqual(hebrew.links.get().suggested_by, "title-rule")

    def test_nothing_suggested_is_ever_exposed(self) -> None:
        recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )
        video = Video.objects.create(
            youtube_id="SECRETID123", title="Shoftim 6 lecture"
        )
        suggest_links([video], TitleSuggester())
        unit_id = recording.part.unit_id
        self.assertEqual(confirmed_videos(unit_id), [])
        VideoLink.objects.update(status="rejected")
        self.assertEqual(confirmed_videos(unit_id), [])
        for path in ("/tanach-study/perakim/shofetim/6/", "/videos/"):
            response = self.client.get(path)
            if response.status_code == 200:
                self.assertNotContains(response, "SECRETID123")

    def test_confirmed_videos_put_our_own_channel_first(self) -> None:
        recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )
        unit = recording.part.unit
        old = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)
        new = datetime.datetime(2025, 1, 1, tzinfo=datetime.UTC)
        guest = Video.objects.create(
            youtube_id="g1", channel="Someone Else", published_at=new
        )
        ours_old = Video.objects.create(
            youtube_id="o1", channel="Tanach Study", published_at=old
        )
        ours_new = Video.objects.create(
            youtube_id="o2", channel="Tanach Study", published_at=new
        )
        hidden = Video.objects.create(
            youtube_id="x1", channel="Tanach Study", embeddable=False
        )
        for video in (guest, ours_old, ours_new, hidden):
            VideoLink.objects.create(video=video, unit=unit, status="confirmed")
        order = [v.youtube_id for v in confirmed_videos(unit.pk)]
        self.assertEqual(order, ["o2", "o1", "g1"])


class FakeYouTube:
    """Serves 120 uploads in two playlists through the same Fetch the real one uses."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.ids = [f"vid{n:03d}" for n in range(120)]

    def __call__(self, url: str) -> dict[str, object]:
        self.calls.append(url)
        params = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))
        resource = url.split("?")[0].rsplit("/", 1)[1]
        if resource == "playlists":
            return {
                "items": [
                    {"id": "PLone", "snippet": {"title": "Masechet Yoma"}},
                    {"id": "PLtwo", "snippet": {"title": "Events"}},
                ]
            }
        if resource == "playlistItems":
            members = {"PLone": self.ids[:60], "PLtwo": self.ids[60:70]}.get(
                params["playlistId"], self.ids
            )
            start = int(params.get("pageToken", "0"))
            page = members[start : start + 50]
            payload: dict[str, object] = {
                "items": [{"contentDetails": {"videoId": v}} for v in page]
            }
            if start + 50 < len(members):
                payload["nextPageToken"] = str(start + 50)
            return payload
        wanted = params["id"].split(",")
        return {
            "items": [
                {
                    "id": v,
                    "snippet": {
                        "title": f"Yoma {int(v[3:]) % 8 + 1}:1 | Jesse Salem | Mishna Study",
                        "description": "d",
                        "publishedAt": "2025-03-01T12:00:00Z",
                        "channelTitle": "Tanach Study",
                    },
                    "contentDetails": {"duration": "PT10M"},
                    "status": {"embeddable": True},
                }
                for v in wanted
            ]
        }


class SyncTests(TestCase):
    def source(self) -> tuple[ApiSource, FakeYouTube]:
        fake = FakeYouTube()
        return ApiSource("KEY", "UC0b52aDc7f8VTtxT-Ktfb6Q", fake), fake

    def test_the_whole_channel_is_read_into_videos(self) -> None:
        source, fake = self.source()
        report = sync_videos(source)
        self.assertEqual((report.created, report.updated, report.gone), (120, 0, 0))
        video = Video.objects.get(youtube_id="vid005")
        self.assertEqual(video.duration_seconds, 600)
        self.assertEqual(video.playlist_ids, ["PLone"])
        self.assertEqual(
            video.published_at, datetime.datetime(2025, 3, 1, 12, tzinfo=datetime.UTC)
        )
        self.assertTrue(all("key=KEY" in url for url in fake.calls))
        # the uploads playlist of channel UCxxxx is UUxxxx
        self.assertTrue(
            any("playlistId=UU0b52aDc7f8VTtxT-Ktfb6Q" in u for u in fake.calls)
        )

    def test_running_it_again_changes_nothing(self) -> None:
        sync_videos(self.source()[0])
        again = sync_videos(self.source()[0])
        self.assertEqual((again.created, again.updated, again.gone), (0, 0, 0))
        self.assertEqual(Video.objects.count(), 120)

    def test_a_video_gone_from_the_channel_is_kept_but_hidden(self) -> None:
        sync_videos(self.source()[0])
        keeper = Video.objects.get(youtube_id="vid000")
        VideoLink.objects.create(video=keeper, status="confirmed")
        Video.objects.create(youtube_id="deleted-on-youtube")
        report = sync_videos(self.source()[0])
        self.assertEqual(report.gone, 1)
        self.assertFalse(Video.objects.get(youtube_id="deleted-on-youtube").embeddable)
        self.assertEqual(Video.objects.count(), 121)

    def test_the_quota_spent_is_counted_and_small(self) -> None:
        source, fake = self.source()
        report = sync_videos(source)
        self.assertEqual(report.quota_used, len(fake.calls))
        self.assertLess(report.quota_used, 200)
        self.assertIn("quota units", report.line())

    def test_the_full_channel_costs_under_two_hundred_units(self) -> None:
        sizes = [playlist.size for playlist in PLAYLISTS]
        self.assertEqual(len(PLAYLISTS), 62)
        self.assertLess(estimate_quota(2120, sizes), 200)

    def test_an_export_file_is_a_source_too(self) -> None:
        path = Path(self.id().replace(".", "_") + ".json")
        try:
            path.write_text(
                json.dumps({"entries": [{"id": "abc", "title": "T", "duration": 61}]})
            )
            report = sync_videos(ExportSource(path))
        finally:
            path.unlink()
        self.assertEqual(report.created, 1)
        self.assertEqual(Video.objects.get().duration_seconds, 61)


class CommandTests(TestCase):
    @override_settings(YOUTUBE_API_KEY="")
    def test_sync_stops_clearly_without_a_key(self) -> None:
        with self.assertRaisesMessage(CommandError, "YOUTUBE_API_KEY is not set"):
            call_command("sync_youtube")

    def test_sync_from_an_export_maps_the_titles(self) -> None:
        make_mishna_library()
        path = Path("export_for_test.json")
        try:
            path.write_text(
                json.dumps(
                    {
                        "entries": [
                            {
                                "id": r["id"],
                                "title": r["title"],
                                "duration": r["duration"],
                            }
                            for r in sample()
                        ]
                    }
                )
            )
            out = StringIO()
            call_command("sync_youtube", "--from-file", str(path), stdout=out)
        finally:
            path.unlink()
        self.assertEqual(Video.objects.count(), len(sample()))
        self.assertIn("confirmed by rule", out.getvalue())
        self.assertTrue(VideoLink.objects.filter(status="confirmed").exists())

    def test_the_ai_provider_is_not_built_in(self) -> None:
        with self.assertRaisesMessage(CommandError, "D-18"):
            call_command("suggest_video_links", "--provider", "ai")

    def test_a_dry_run_writes_nothing(self) -> None:
        make_recording(section="shofetim", section_title="Shofetim", unit="6")
        Video.objects.create(youtube_id="d1", title="Shoftim 6")
        out = StringIO()
        call_command("suggest_video_links", "--dry-run", stdout=out)
        self.assertEqual(VideoLink.objects.count(), 0)
        self.assertIn("1 suggested", out.getvalue())
        self.assertIn("estimated cost $0.00", out.getvalue())

    def test_the_limit_stops_early(self) -> None:
        make_recording(section="shofetim", section_title="Shofetim", unit="6")
        for n in range(3):
            Video.objects.create(youtube_id=f"l{n}", title="Shoftim 6")
        call_command("suggest_video_links", "--limit", "2", stdout=StringIO())
        self.assertEqual(VideoLink.objects.count(), 2)

    @override_settings(VIDEOS_PAUSE_ON_SHABBAT=True)
    def test_the_shabbat_pause_only_applies_when_it_is_on(self) -> None:
        self.assertFalse(auto_confirm_allowed(datetime.date(2026, 12, 12)))  # Shabbat
        self.assertFalse(
            auto_confirm_allowed(datetime.date(2026, 10, 3))
        )  # Sukkot, Shabbat too
        self.assertFalse(auto_confirm_allowed(datetime.date(2026, 9, 21)))  # Yom Kippur
        self.assertTrue(auto_confirm_allowed(datetime.date(2026, 12, 9)))  # a Wednesday

    @override_settings(VIDEOS_PAUSE_ON_SHABBAT=False)
    def test_without_the_setting_shabbat_changes_nothing(self) -> None:
        self.assertTrue(auto_confirm_allowed(datetime.date(2026, 12, 12)))


class AdminTests(TestCase):
    def setUp(self) -> None:
        self.staff = make_learner("staff", is_staff=True, is_superuser=True)
        unit = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        ).part.unit
        self.video = Video.objects.create(youtube_id="a1", title="Shoftim 6")
        self.link = VideoLink.objects.create(video=self.video, unit=unit)
        self.other = VideoLink.objects.create(
            video=Video.objects.create(youtube_id="a2"), unit=unit
        )

    def request(self) -> HttpRequest:
        request = RequestFactory().post("/admin/")
        request.user = self.staff
        return request

    def test_confirm_records_who_and_when(self) -> None:
        admin = VideoLinkAdmin(VideoLink, admin_site)
        with mock.patch.object(VideoLinkAdmin, "message_user"):
            admin.confirm_selected(
                self.request(), VideoLink.objects.filter(pk=self.link.pk)
            )
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, "confirmed")
        self.assertEqual(self.link.confirmed_by_id, self.staff.pk)
        self.assertIsNotNone(self.link.confirmed_at)
        self.other.refresh_from_db()
        self.assertEqual(self.other.status, "suggested")

    def test_reject_keeps_the_row(self) -> None:
        admin = VideoLinkAdmin(VideoLink, admin_site)
        with mock.patch.object(VideoLinkAdmin, "message_user"):
            admin.reject_selected(
                self.request(), VideoLink.objects.filter(pk=self.link.pk)
            )
        self.link.refresh_from_db()
        self.assertEqual(self.link.status, "rejected")

    def test_the_status_filter_page_loads_for_staff(self) -> None:
        self.client.force_login(self.staff)
        response = self.client.get("/admin/tssite/videolink/?status=suggested")
        self.assertEqual(response.status_code, 200)
