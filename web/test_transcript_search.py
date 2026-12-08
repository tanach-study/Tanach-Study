"""Search inside the classes on /search/ (Track B, N3, GAP-CHECK G2)."""

import json

from django.test import TestCase, override_settings

from tssite.test_transcripts import FIXTURE, shofetim_6
from tssite.testing import CDN_STORAGE
from tssite.transcripts.api import Transcript, TranscriptStatus, import_transcripts

ON = {"TRANSCRIPT_SEARCH_ENABLED": True}


@override_settings(**CDN_STORAGE)
class TranscriptSearchPageTests(TestCase):
    def setUp(self) -> None:
        self.recording = shofetim_6()
        import_transcripts([("fixture", json.loads(FIXTURE.read_text()))])

    def test_off_by_default(self) -> None:
        Transcript.objects.update(status=TranscriptStatus.PUBLISHED)
        response = self.client.get("/search/", {"q": "winepress"})
        self.assertNotContains(response, "What the teachers said")
        self.assertNotContains(response, "seek.js")

    @override_settings(**ON)
    def test_a_published_transcript_links_to_the_moment(self) -> None:
        Transcript.objects.update(status=TranscriptStatus.PUBLISHED)
        response = self.client.get("/search/", {"q": "winepress"})
        self.assertContains(response, "What the teachers said")
        self.assertContains(
            response,
            f'href="/tanach-study/perakim/shofetim/6/#t=0&amp;r={self.recording.id}"',
        )
        self.assertContains(response, ">0:00</a>")
        self.assertContains(response, "seek.js")
        self.assertNotContains(response, "not yet checked")
        self.assertNotContains(response, "Nothing matches")

    @override_settings(**ON)
    def test_hebrew_lines_are_right_to_left(self) -> None:
        Transcript.objects.update(status=TranscriptStatus.PUBLISHED)
        response = self.client.get("/search/", {"q": "בגת"})
        self.assertContains(response, ">0:06</a>")
        self.assertContains(response, '<span dir="rtl">וגדעון')

    @override_settings(**ON)
    def test_machine_drafts_stay_hidden(self) -> None:
        response = self.client.get("/search/", {"q": "winepress"})
        self.assertNotContains(response, "What the teachers said")

    @override_settings(**ON, TRANSCRIPT_SEARCH_DRAFTS_ENABLED=True)
    def test_drafts_flag_shows_them_marked(self) -> None:
        response = self.client.get("/search/", {"q": "winepress"})
        self.assertContains(response, "What the teachers said")
        self.assertContains(response, "Machine transcript, not yet checked by a person")
