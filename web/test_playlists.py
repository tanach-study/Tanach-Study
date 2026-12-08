"""Playlists: a learner's own podcast (spec 58, J8)."""

import datetime
import json
import uuid
from unittest import mock
from xml.etree import ElementTree

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from tssite.progress.api import (
    LearnerSettings,
    Playlist,
    PlaylistItem,
    add_recording,
    create_playlist,
    update_playlist,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

ON: dict[str, object] = {"PLAYLISTS_ENABLED": True, **GOOGLE_ON, **CDN_STORAGE}
UTC = datetime.UTC


def at(
    year: int, month: int, day: int, hour: int, minute: int
) -> "mock._patch[mock.MagicMock]":
    moment = datetime.datetime(year, month, day, hour, minute, tzinfo=UTC)
    return mock.patch("tssite.feeds.playlist._now", return_value=moment)


@override_settings(**ON)
class PlaylistTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.recordings = [
            make_recording(
                section="shofetim",
                section_title="Shofetim",
                unit=str(n),
                audio=f"s/{n}.mp3",
            )
            for n in range(1, 6)
        ]

    def feed(self, playlist: Playlist) -> ElementTree.Element:
        response = self.client.get(f"/feeds/podcast/playlist/{playlist.feed_token}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        return ElementTree.fromstring(response.content)

    def titles(self, root: ElementTree.Element) -> list[str]:
        return [str(item.findtext("title")) for item in root.iter("item")]

    def test_make_add_order_and_delete_from_the_pages(self) -> None:
        self.client.force_login(self.learner)
        made = self.client.post(
            "/accounts/playlists/", {"title": "Shofetim with three teachers"}
        )
        playlist = Playlist.objects.get(user=self.learner)
        self.assertRedirects(
            made, f"/accounts/playlists/{playlist.id}/", fetch_redirect_response=False
        )
        page = f"/accounts/playlists/{playlist.id}/"
        for recording in self.recordings[:3]:
            self.client.post(page, {"action": "add", "recording": recording.pk})
        again = self.client.post(
            page, {"action": "add", "recording": self.recordings[0].pk}
        )
        self.assertIn("note=already", again["Location"])
        items = list(playlist.items.order_by("sort"))
        self.assertEqual(
            [i.recording_id for i in items], [r.pk for r in self.recordings[:3]]
        )
        self.client.post(page, {"action": "down", "item": items[0].pk})
        self.client.post(page, {"action": "up", "item": items[2].pk})
        order = list(
            playlist.items.order_by("sort").values_list("recording_id", flat=True)
        )
        self.assertEqual(
            order, [self.recordings[1].pk, self.recordings[2].pk, self.recordings[0].pk]
        )
        # Drag and drop sends the whole order
        ids = list(playlist.items.order_by("sort").values_list("id", flat=True))
        ok = self.client.post(
            f"{page}reorder/",
            json.dumps({"items": ids[::-1]}),
            content_type="application/json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(
            list(playlist.items.order_by("sort").values_list("id", flat=True)),
            ids[::-1],
        )
        stale = self.client.post(
            f"{page}reorder/",
            json.dumps({"items": ids[:2]}),
            content_type="application/json",
        )
        self.assertEqual(stale.status_code, 409)
        self.client.post(page, {"action": "remove", "item": ids[0]})
        self.assertEqual(
            list(playlist.items.values_list("sort", flat=True).order_by("sort")), [0, 1]
        )
        shown = self.client.get(page + "?q=shofetim 4")
        self.assertContains(shown, "Shofetim 4")
        self.assertContains(shown, str(playlist.feed_token))
        self.assertIn("no-store", shown["Cache-Control"])
        self.client.post(page, {"action": "delete"})
        self.assertFalse(Playlist.objects.exists())

    def test_only_the_owner_and_signed_in(self) -> None:
        playlist = create_playlist(self.learner, "Mine")
        page = f"/accounts/playlists/{playlist.id}/"
        self.assertEqual(self.client.get(page).status_code, 302)
        self.client.force_login(make_learner("yael"))
        self.assertEqual(self.client.get(page).status_code, 404)
        self.assertEqual(self.client.post(page, {"action": "delete"}).status_code, 404)
        self.assertTrue(Playlist.objects.filter(id=playlist.id).exists())

    def test_unpaced_feed_has_everything_in_order_with_stable_guids(self) -> None:
        playlist = create_playlist(self.learner, "שופטים")
        for recording in self.recordings[:3]:
            add_recording(playlist, recording.pk)
        root = self.feed(playlist)
        self.assertEqual(root.findtext("channel/title"), "Tanach Study: שופטים")
        titles = self.titles(root)
        self.assertEqual(len(titles), 3)
        # Newest first: the last item is released last
        self.assertEqual(titles[0], "Shofetim 3 (שופטים ג׳)")
        guids = [item.findtext("guid") for item in root.iter("item")]
        self.assertEqual(
            guids[2], f"urn:tanachstudy:playlist-item:{self.recordings[0].pk}"
        )
        enclosure = next(root.iter("enclosure"))
        self.assertEqual(enclosure.get("type"), "audio/mpeg")

    def test_paced_feed_skips_shabbat_in_the_owners_zone(self) -> None:
        LearnerSettings.objects.create(user=self.learner, timezone="Asia/Jerusalem")
        playlist = create_playlist(self.learner, "One a day")
        for recording in self.recordings:
            add_recording(playlist, recording.pk)
        # From Thursday, one a learning day
        update_playlist(
            playlist,
            title="One a day",
            description="",
            pace_per_day=1,
            start_date=datetime.date(2026, 12, 10),
        )
        with at(2026, 12, 9, 12, 0):
            self.assertEqual(self.titles(self.feed(playlist)), [])
        with at(2026, 12, 12, 12, 0):  # Shabbat: Thursday's and Friday's only
            self.assertEqual(len(self.titles(self.feed(playlist))), 2)
        with at(2026, 12, 12, 22, 30):  # already Sunday in Jerusalem
            self.assertEqual(len(self.titles(self.feed(playlist))), 3)
        update_playlist(
            playlist,
            title="Two a day",
            description="",
            pace_per_day=2,
            start_date=datetime.date(2026, 12, 10),
        )
        with at(2026, 12, 11, 12, 0):
            self.assertEqual(len(self.titles(self.feed(playlist))), 4)
        # Pacing off: everything
        update_playlist(
            playlist, title="All", description="", pace_per_day=3, start_date=None
        )
        self.assertIsNone(Playlist.objects.get(id=playlist.id).pace_per_day)
        self.assertEqual(len(self.titles(self.feed(playlist))), 5)

    def test_wrong_or_replaced_token_is_404(self) -> None:
        playlist = create_playlist(self.learner, "Mine")
        old = playlist.feed_token
        self.assertEqual(
            self.client.get(f"/feeds/podcast/playlist/{uuid.uuid4()}").status_code, 404
        )
        self.client.force_login(self.learner)
        self.client.post(f"/accounts/playlists/{playlist.id}/", {"action": "token"})
        self.client.logout()
        self.assertEqual(
            self.client.get(f"/feeds/podcast/playlist/{old}").status_code, 404
        )
        playlist.refresh_from_db()
        self.assertNotEqual(playlist.feed_token, old)
        User.objects.filter(pk=self.learner.pk).update(is_active=False)
        self.assertEqual(
            self.client.get(
                f"/feeds/podcast/playlist/{playlist.feed_token}"
            ).status_code,
            404,
        )

    def test_deleting_the_account_deletes_playlists(self) -> None:
        playlist = create_playlist(self.learner, "Mine")
        add_recording(playlist, self.recordings[0].pk)
        self.learner.delete()
        self.assertFalse(Playlist.objects.exists())
        self.assertFalse(PlaylistItem.objects.exists())


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class OffTests(TestCase):
    def test_off_by_default(self) -> None:
        learner = make_learner()
        playlist = create_playlist(learner, "Mine")
        self.assertEqual(
            self.client.get(
                f"/feeds/podcast/playlist/{playlist.feed_token}"
            ).status_code,
            404,
        )
        self.client.force_login(learner)
        self.assertEqual(self.client.get("/accounts/playlists/").status_code, 404)
        self.assertNotContains(self.client.get("/accounts/me/"), "/accounts/playlists/")
