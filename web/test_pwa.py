"""Slice 06: the installable app (manifest, service worker, offline page)."""

import json
import re

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_recording
from web.views.pwa import NEVER_CACHE_PREFIXES, PRECACHE_STATIC, worker_version


class ManifestTests(SimpleTestCase):
    def manifest(self) -> dict[str, object]:
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        self.assertIn("public", response["Cache-Control"])
        self.assertNotIn("Set-Cookie", response.headers)
        data: dict[str, object] = json.loads(response.content)
        return data

    def test_installable(self) -> None:
        data = self.manifest()
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["id"], "/")
        self.assertEqual(data["scope"], "/")
        self.assertIn("24 books of Tanach", str(data["description"]))
        icons = data["icons"]
        assert isinstance(icons, list)
        sizes = {icon["sizes"] for icon in icons}
        self.assertTrue({"192x192", "512x512"} <= sizes)
        for icon in icons:
            name = icon["src"].removeprefix("/static/")
            with self.subTest(icon=name):
                self.assertIsNotNone(finders.find(name))

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_without_sign_in_the_app_opens_the_home_page(self) -> None:
        data = self.manifest()
        self.assertEqual(data["start_url"], "/")
        self.assertNotIn("shortcuts", data)

    @override_settings(**GOOGLE_ON)
    def test_with_sign_in_the_app_opens_on_today(self) -> None:
        data = self.manifest()
        self.assertEqual(data["start_url"], "/accounts/today/?source=pwa")
        shortcuts = data["shortcuts"]
        assert isinstance(shortcuts, list)
        self.assertEqual([s["name"] for s in shortcuts], ["Today", "My learning"])


class ServiceWorkerTests(SimpleTestCase):
    def test_served_from_the_root_never_cached_long(self) -> None:
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/javascript"))
        self.assertEqual(response["Cache-Control"], "no-cache, max-age=0")
        self.assertEqual(response["Service-Worker-Allowed"], "/")
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertNotIn("Content-Security-Policy", response.headers)

    def test_it_stores_only_files_that_exist(self) -> None:
        body = self.client.get("/sw.js").content.decode()
        self.assertIn(f"var VERSION = '{worker_version()}';", body)
        for name in PRECACHE_STATIC:
            with self.subTest(name=name):
                self.assertIn(f"'/static/{name}'", body)
                self.assertIsNotNone(finders.find(name))

    def test_it_never_touches_private_paths_or_audio(self) -> None:
        body = self.client.get("/sw.js").content.decode()
        never = re.search(r"var NEVER = \[(.*?)\];", body)
        assert never is not None
        listed = re.findall(r"'([^']+)'", never.group(1))
        self.assertEqual(listed, list(NEVER_CACHE_PREFIXES))
        self.assertIn("/accounts/", listed)
        self.assertIn("request.headers.has('range')", body)
        self.assertIn("request.method !== 'GET'", body)
        # pages are kept only when public, never when private or by cookie
        self.assertIn("control.indexOf('private') === -1", body)
        self.assertIn("indexOf('cookie') === -1", body)

    def test_html_is_not_escaped_into_the_script(self) -> None:
        body = self.client.get("/sw.js").content.decode()
        self.assertNotIn("&#x27;", body)
        self.assertNotIn("&amp;", body)


class OfflinePageTests(SimpleTestCase):
    def test_offline_page(self) -> None:
        response = self.client.get("/offline/")
        self.assertContains(response, "You're offline")
        self.assertIn("public", response["Cache-Control"])


@override_settings(**CDN_STORAGE)
class EveryPageRegistersTheWorkerTests(TestCase):
    def test_marketing_and_study_pages(self) -> None:
        make_recording()
        for path in ("/", "/about/", "/tanach-study/perakim/yehoshua/1/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertContains(response, 'rel="manifest"')
                self.assertContains(response, "web/js/pwa.js")
