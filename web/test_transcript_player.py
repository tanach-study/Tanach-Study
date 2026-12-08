"""The live transcript player (spec 48, Track B N4): the JSON and VTT, and the
Transcript button on the players."""

import json
import re

from django.test import TestCase, override_settings

from tssite.test_transcripts import FIXTURE, shofetim_6
from tssite.testing import CDN_STORAGE
from tssite.transcripts.api import Transcript, TranscriptStatus, import_transcripts

ON = {"TRANSCRIPT_PLAYER_ENABLED": True}
PEREK = "/tanach-study/perakim/shofetim/6/"


@override_settings(**CDN_STORAGE)
class TranscriptPlayerTests(TestCase):
    def setUp(self) -> None:
        self.recording = shofetim_6()
        import_transcripts([("fixture", json.loads(FIXTURE.read_text()))])
        self.json_url = f"/transcripts/{self.recording.id}.json"
        self.vtt_url = f"/transcripts/{self.recording.id}.vtt"

    def publish(self) -> None:
        Transcript.objects.update(status=TranscriptStatus.PUBLISHED)

    def test_off_by_default(self) -> None:
        self.publish()
        self.assertEqual(self.client.get(self.json_url).status_code, 404)
        self.assertEqual(self.client.get(self.vtt_url).status_code, 404)
        page = self.client.get(PEREK)
        self.assertNotContains(page, "data-transcript")
        self.assertNotContains(page, "transcript.js")

    @override_settings(**ON)
    def test_unpublished_transcripts_are_404(self) -> None:
        for status in (TranscriptStatus.MACHINE, TranscriptStatus.IN_REVIEW):
            Transcript.objects.update(status=status)
            self.assertEqual(self.client.get(self.json_url).status_code, 404)
            self.assertEqual(self.client.get(self.vtt_url).status_code, 404)
        self.assertEqual(self.client.get("/transcripts/999999.json").status_code, 404)
        self.assertNotContains(self.client.get(PEREK), " data-transcript ")

    @override_settings(**ON)
    def test_the_json_has_every_line_in_order(self) -> None:
        self.publish()
        response = self.client.get(self.json_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("s-maxage", response["Cache-Control"])
        data = response.json()
        self.assertEqual(data["recording"], self.recording.id)
        self.assertEqual(len(data["lines"]), 4)
        self.assertEqual(data["lines"][1][:2], [6200, 12040])
        self.assertEqual(data["lines"][1][3], "he")
        self.assertIn("וגדעון", response.content.decode())

    @override_settings(**ON)
    def test_the_vtt_is_valid(self) -> None:
        self.publish()
        response = self.client.get(self.vtt_url)
        self.assertEqual(response["Content-Type"], "text/vtt; charset=utf-8")
        body = response.content.decode()
        self.assertTrue(body.startswith("WEBVTT\n\n1\n00:00:00.980 --> 00:00:06.200\n"))
        cue = re.compile(r"^\d\d:\d\d:\d\d\.\d{3} --> \d\d:\d\d:\d\d\.\d{3}$")
        blocks = body.strip().split("\n\n")[1:]
        self.assertEqual(len(blocks), 4)
        for block in blocks:
            number, times, text = block.split("\n")
            self.assertTrue(number.isdigit())
            self.assertRegex(times, cue)
            self.assertNotIn("-->", text)

    @override_settings(**ON)
    def test_the_player_gets_a_transcript_button(self) -> None:
        self.publish()
        page = self.client.get(PEREK)
        self.assertContains(
            page, f'data-recording-id="{self.recording.id}" data-transcript controls'
        )
        self.assertContains(page, "data-transcript-panel")
        self.assertContains(page, "transcript.js")
