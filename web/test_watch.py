"""Spec 21: the Watch tab, today's video, the video message and the video pages."""

import datetime
import re
from unittest import mock

from allauth.account.models import EmailAddress
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.test import TestCase, override_settings
from django.utils.html import escape

from tssite.media.api import PLAYLISTS, Video, VideoLink
from tssite.progress.api import LearnerSettings
from tssite.reminders.api import send_due_reminders
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
SHOFETIM = "/tanach-study/perakim/shofetim/6/"


def video(youtube_id: str, **fields: object) -> Video:
    return Video.objects.create(youtube_id=youtube_id, **fields)


class WatchTabTests(TestCase):
    def setUp(self) -> None:
        self.recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )
        self.unit = self.recording.part.unit

    def link(self, youtube_id: str, status: str, **fields: object) -> Video:
        item = video(
            youtube_id, title="Gideon and the fleece", channel="Tanach Study", **fields
        )
        VideoLink.objects.create(video=item, unit=self.unit, status=status)
        return item

    def test_a_confirmed_video_shows_a_watch_tab(self) -> None:
        self.link("CONFIRMED01", "confirmed", duration_seconds=3725)
        response = self.client.get(SHOFETIM)
        self.assertContains(response, 'id="tab-watch"')
        self.assertContains(response, 'id="watch"')
        self.assertContains(response, 'data-youtube-id="CONFIRMED01"')
        self.assertContains(
            response, "https://i.ytimg.com/vi/CONFIRMED01/hqdefault.jpg"
        )
        self.assertContains(response, "1:02:05")
        self.assertContains(response, "Gideon and the fleece")

    def test_only_suggested_links_show_no_watch_tab(self) -> None:
        self.link("SUGGESTED01", "suggested")
        response = self.client.get(SHOFETIM)
        self.assertNotContains(response, "SUGGESTED01")
        self.assertNotContains(response, 'id="tab-watch"')
        self.assertNotContains(response, 'id="watch"')

    def test_a_rejected_or_not_embeddable_video_is_not_shown(self) -> None:
        self.link("REJECTED01", "rejected")
        self.link("HIDDEN0001", "confirmed", embeddable=False)
        response = self.client.get(SHOFETIM)
        self.assertNotContains(response, "REJECTED01")
        self.assertNotContains(response, "HIDDEN0001")

    def test_nothing_loads_from_youtube_before_a_click(self) -> None:
        self.link("CONFIRMED02", "confirmed")
        html = self.client.get(SHOFETIM).content.decode()
        self.assertNotRegex(html, r"<iframe")
        self.assertNotIn("youtube-nocookie.com", html)
        self.assertNotIn("youtube.com/iframe_api", html)
        # the thumbnail's own host and the link out are all there is
        hosts = set(re.findall(r'(?:src|href)="https://([^/"]+)', html))
        self.assertTrue({"i.ytimg.com", "www.youtube.com"} <= hosts)

    def test_the_script_is_first_party_and_the_csp_allows_the_player(self) -> None:
        self.link("CONFIRMED03", "confirmed")
        response = self.client.get(SHOFETIM)
        self.assertContains(response, "/static/web/js/lite-youtube.js")
        csp = response["Content-Security-Policy-Report-Only"]
        self.assertIn(
            "frame-src https://www.youtube.com https://www.youtube-nocookie.com", csp
        )
        self.assertIn("https://i.ytimg.com", csp.split("img-src")[1].split(";")[0])
        self.assertNotIn("script-src 'self' https://www.youtube", csp)

    def test_a_hebrew_title_keeps_its_direction(self) -> None:
        item = video("HEBREW00001", title="גדעון והגיזה", channel="Tanach Study")
        VideoLink.objects.create(video=item, unit=self.unit, status="confirmed")
        self.assertContains(
            self.client.get(SHOFETIM), '<figcaption dir="auto">גדעון והגיזה'
        )

    def test_our_own_channel_comes_first(self) -> None:
        old = datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC)
        new = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
        guest = video(
            "GUEST000001", channel="Someone Else", published_at=new, title="Guest"
        )
        ours = video(
            "OWN00000001", channel="Tanach Study", published_at=old, title="Ours"
        )
        for item in (guest, ours):
            VideoLink.objects.create(video=item, unit=self.unit, status="confirmed")
        html = self.client.get(SHOFETIM).content.decode()
        self.assertLess(html.index("OWN00000001"), html.index("GUEST000001"))

    def test_a_recordings_own_youtube_link_is_not_shown_twice(self) -> None:
        self.recording.video_url = "https://www.youtube.com/watch?v=CONFIRMED04"
        self.recording.save()
        self.link("CONFIRMED04", "confirmed")
        html = self.client.get(SHOFETIM).content.decode()
        self.assertEqual(html.count('data-youtube-id="CONFIRMED04"'), 1)
        self.assertNotIn("on YouTube</a></li>", html)

    def test_a_recording_with_only_its_old_link_still_has_a_watch_tab(self) -> None:
        self.recording.video_url = "https://www.youtube.com/watch?v=OLDLINK0001"
        self.recording.save()
        response = self.client.get(SHOFETIM)
        self.assertContains(response, 'id="tab-watch"')
        self.assertContains(response, "on YouTube</a></li>")

    def test_a_text_only_perek_can_have_videos_too(self) -> None:
        # Shofetim 7 has no recording: the perek page shows its text, and a video
        make_recording(section="shofetim", section_title="Shofetim", unit="1")
        other = make_recording(
            section="shofetim", section_title="Shofetim", unit="7"
        ).part.unit
        item = video("TEXTONLY001", channel="Tanach Study")
        VideoLink.objects.create(video=item, unit=other, status="confirmed")
        response = self.client.get("/tanach-study/perakim/shofetim/7/")
        self.assertContains(response, 'data-youtube-id="TEXTONLY001"')


class OtherPagesTests(TestCase):
    def test_mishna_perek_has_a_watch_section(self) -> None:
        recording = make_recording(
            division="mishna",
            segment="moed",
            section="yoma",
            section_title="Yoma",
            unit="3",
            part="1",
        )
        item = video("MISHNAVID01", channel="Tanach Study", title="Yoma 3:1")
        VideoLink.objects.create(
            video=item, unit=recording.part.unit, status="confirmed"
        )
        response = self.client.get("/mishna-study/perek/moed/yoma/3/")
        self.assertContains(response, 'data-youtube-id="MISHNAVID01"')

    def test_a_daf_page_has_a_watch_section(self) -> None:
        recording = make_recording(
            division="talmud", segment="nezikin", section="makkot", unit="5"
        )
        item = video("DAFVIDEO001", channel="Tanach Study")
        VideoLink.objects.create(
            video=item, unit=recording.part.unit, status="confirmed", kind="daf"
        )
        response = self.client.get("/talmud-study/dapim/nezikin/makkot/5/")
        self.assertContains(response, 'data-youtube-id="DAFVIDEO001"')

    def test_a_parasha_page_has_a_watch_section(self) -> None:
        recording = make_recording(
            division="torah",
            segment="",
            section="bereshit",
            section_title="Bereshit",
            unit="noach",
            part="1",
        )
        item = video("PARASHAVID1", channel="Tanach Study")
        VideoLink.objects.create(
            video=item, unit=recording.part.unit, status="confirmed", kind="parasha"
        )
        response = self.client.get("/parasha-study/perakim/bereshit/noach/")
        self.assertContains(response, 'data-youtube-id="PARASHAVID1"')


class VideoPagesTests(TestCase):
    def setUp(self) -> None:
        self.unit = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        ).part.unit
        self.playlist = next(p for p in PLAYLISTS if "Celebration" in p.title)
        self.other = next(p for p in PLAYLISTS if "Nach Siyum 2017" in p.title)

    def event(
        self, youtube_id: str, playlist: str, year: int, status: str = "confirmed"
    ) -> None:
        item = video(
            youtube_id,
            title=f"Siyum {youtube_id}",
            channel="Tanach Study",
            playlist_ids=[playlist],
            published_at=datetime.datetime(year, 6, 1, tzinfo=datetime.UTC),
        )
        VideoLink.objects.create(video=item, kind="event", status=status)

    def test_the_events_page_groups_by_playlist_newest_first(self) -> None:
        self.event("EVENTOLD001", self.other.playlist_id, 2017)
        self.event("EVENTNEW001", self.playlist.playlist_id, 2024)
        html = self.client.get("/videos/events/").content.decode()
        self.assertIn(escape(self.playlist.title), html)
        self.assertIn(escape(self.other.title), html)
        self.assertLess(
            html.index(escape(self.playlist.title)),
            html.index(escape(self.other.title)),
        )
        self.assertLess(html.index("EVENTNEW001"), html.index("EVENTOLD001"))

    def test_the_events_page_shows_no_unconfirmed_event(self) -> None:
        self.event("EVENTSUGG01", self.playlist.playlist_id, 2024, status="suggested")
        response = self.client.get("/videos/events/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "EVENTSUGG01")
        self.assertContains(response, "appear here once a person has confirmed")

    def test_the_library_lists_confirmed_videos_by_track(self) -> None:
        item = video("LIBNACH0001", channel="Tanach Study", title="Gideon")
        VideoLink.objects.create(video=item, unit=self.unit, status="confirmed")
        hidden = video("LIBHIDDEN01", channel="Tanach Study", title="Hidden")
        VideoLink.objects.create(video=hidden, unit=self.unit, status="suggested")
        response = self.client.get("/videos/")
        self.assertContains(response, 'id="perek"')
        self.assertContains(response, "Nach")
        self.assertContains(response, 'data-youtube-id="LIBNACH0001"')
        self.assertNotContains(response, "LIBHIDDEN01")

    def test_both_pages_are_public_and_cached_like_other_db_pages(self) -> None:
        for path in ("/videos/", "/videos/events/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("s-maxage", response["Cache-Control"])
            self.assertNotIn("Set-Cookie", response)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class WatchPreferenceTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [
            make_recording(unit=str(n), audio=f"y/{n}.mp3") for n in range(1, 11)
        ]
        self.learner = make_learner()
        self.client.force_login(self.learner)
        self.schedule = Schedule.objects.create(
            owner=self.learner,
            name="Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )
        self.third = self.recordings[2].part.unit
        item = video("TODAYVIDEO1", channel="Tanach Study", title="Yehoshua 3")
        VideoLink.objects.create(video=item, unit=self.third, status="confirmed")

    def today(self) -> str:
        moment = datetime.datetime(2026, 12, 8, 12, tzinfo=datetime.UTC)
        with mock.patch("web.views.today._now", return_value=moment):
            return self.client.get("/accounts/today/").content.decode()

    def test_listen_is_the_default(self) -> None:
        html = self.today()
        self.assertNotIn("TODAYVIDEO1", html)
        self.assertIn("<audio", html)

    def test_watch_puts_todays_video_on_today(self) -> None:
        response = self.client.post(
            f"/accounts/schedule/{self.schedule.id}/media/", {"media": "watch"}
        )
        self.assertRedirects(
            response, "/accounts/schedule/", fetch_redirect_response=False
        )
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.media_pref, "watch")
        html = self.today()
        self.assertIn('data-youtube-id="TODAYVIDEO1"', html)
        self.assertNotIn("<iframe", html)

    def test_watch_with_no_video_still_plays_the_audio(self) -> None:
        VideoLink.objects.all().delete()
        self.client.post(
            f"/accounts/schedule/{self.schedule.id}/media/", {"media": "watch"}
        )
        html = self.today()
        self.assertNotIn("data-youtube-id", html)
        self.assertIn("<audio", html)

    def test_a_bad_choice_is_refused(self) -> None:
        response = self.client.post(
            f"/accounts/schedule/{self.schedule.id}/media/", {"media": "read"}
        )
        self.assertEqual(response.status_code, 400)

    def test_json_when_asked(self) -> None:
        response = self.client.post(
            f"/accounts/schedule/{self.schedule.id}/media/",
            {"media": "watch"},
            headers={"Accept": "application/json"},
        )
        self.assertEqual(response.json(), {"media": "watch"})

    def test_nobody_else_can_change_it(self) -> None:
        stranger = make_learner("stranger")
        self.client.force_login(stranger)
        response = self.client.post(
            f"/accounts/schedule/{self.schedule.id}/media/", {"media": "watch"}
        )
        self.assertEqual(response.status_code, 404)
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.media_pref, "listen")

    def test_it_needs_a_post_and_a_signed_in_learner(self) -> None:
        url = f"/accounts/schedule/{self.schedule.id}/media/"
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.post(url, {"media": "watch"}).status_code, 302)

    def test_the_schedule_page_has_the_toggle(self) -> None:
        response = self.client.get("/accounts/schedule/")
        self.assertContains(
            response, f'action="/accounts/schedule/{self.schedule.id}/media/"'
        )
        self.assertContains(response, 'name="media" value="watch"')

    def test_a_featured_schedule_stays_on_listen(self) -> None:
        featured = Schedule.objects.create(
            name="Shnayim", start_date=D(2026, 12, 6), is_featured=True, slug="shnayim"
        )
        response = self.client.post(
            f"/accounts/schedule/{featured.id}/media/", {"media": "watch"}
        )
        self.assertEqual(response.status_code, 404)


@override_settings(
    REMINDER_SITE_URL="https://www.example.com",
    REMINDER_FROM_EMAIL="Tanach Study <reminders@example.com>",
    REMINDER_SENDER="django",
    **CDN_STORAGE,
)
class WatchMessageTests(TestCase):
    NOW = datetime.datetime(2026, 12, 8, 12, 5, tzinfo=datetime.UTC)  # Tuesday 7:05 NY

    def setUp(self) -> None:
        self.recordings = [make_recording(unit=str(n)) for n in range(1, 11)]
        user = make_learner("dina")
        EmailAddress.objects.create(
            user=user, email=user.email, verified=True, primary=True
        )
        LearnerSettings.objects.create(
            user=user,
            timezone="America/New_York",
            reminder_enabled=True,
            reminder_time=datetime.time(7, 0),
        )
        self.schedule = Schedule.objects.create(
            owner=user,
            name="Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )
        item = video("MESSAGEVID1", channel="Tanach Study")
        VideoLink.objects.create(
            video=item, unit=self.recordings[2].part.unit, status="confirmed"
        )

    def sent(self) -> EmailMultiAlternatives:
        send_due_reminders(self.NOW)
        message = mail.outbox[0]
        assert isinstance(message, EmailMultiAlternatives)
        return message

    def test_listen_has_no_video_link(self) -> None:
        message = self.sent()
        self.assertNotIn("youtu.be", message.body)
        self.assertIn("Listen now", message.body)

    def test_watch_links_the_video_with_a_short_link(self) -> None:
        Schedule.objects.filter(pk=self.schedule.pk).update(media_pref="watch")
        message = self.sent()
        self.assertIn("Watch: https://youtu.be/MESSAGEVID1", message.body)
        self.assertIn("Listen instead", message.body)
        html = str(message.alternatives[0][0])
        self.assertIn('href="https://youtu.be/MESSAGEVID1"', html)

    def test_watch_without_a_video_is_the_usual_email(self) -> None:
        VideoLink.objects.all().delete()
        Schedule.objects.filter(pk=self.schedule.pk).update(media_pref="watch")
        message = self.sent()
        self.assertNotIn("youtu.be", message.body)
        self.assertIn("Listen now", message.body)
