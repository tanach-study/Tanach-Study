"""Spec 70: offline downloads (the button, the /downloads/ page, the worker)."""

from django.test import TestCase, override_settings

from tssite.testing import CDN_STORAGE, make_recording

ON = override_settings(OFFLINE_DOWNLOADS_ENABLED=True, **CDN_STORAGE)


class OfflineDownloadTests(TestCase):
    def setUp(self) -> None:
        make_recording(unit="3", audio="nach/yehoshua/3.mp3")

    @override_settings(**CDN_STORAGE)
    def test_off_by_default(self) -> None:
        self.assertEqual(self.client.get("/downloads/").status_code, 404)
        self.assertNotContains(self.client.get("/"), "offline.js")
        self.assertNotIn("/downloads/", self.client.get("/sw.js").content.decode())

    @ON
    def test_pages_load_the_download_manager(self) -> None:
        self.assertContains(self.client.get("/"), "web/js/offline.js")
        page = self.client.get("/downloads/")
        self.assertContains(page, "data-downloads")
        # The same for everyone, so it may be cached and works offline
        self.assertIn("public", page["Cache-Control"])

    @ON
    def test_the_worker_answers_downloaded_audio_with_ranges(self) -> None:
        worker = self.client.get("/sw.js").content.decode()
        self.assertIn("'/offline-audio/'", worker)
        self.assertIn("status: 206", worker)
        self.assertIn("Content-Range", worker)
        # The download store survives a new worker version
        self.assertIn("key !== AUDIO_CACHE", worker)
        self.assertIn("'/downloads/'", worker)
