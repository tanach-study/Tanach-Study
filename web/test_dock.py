import datetime
from unittest import mock

from django.test import TestCase

from tssite.core.files import cdn_url
from tssite.people.api import Teacher
from tssite.testing import make_recording


class DockTests(TestCase):
    def setUp(self) -> None:
        # The storage backend needs a bucket name that CI does not have; build the
        # CDN URL from the stored path instead
        patcher = mock.patch(
            "web.views.tanach.file_url", side_effect=lambda f: cdn_url(str(f))
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    @classmethod
    def setUpTestData(cls) -> None:
        teacher = Teacher.objects.create(
            title="Mr.", fname="Eli", lname="Cabasso", short_bio="x", long_bio="x"
        )
        for unit in ("1", "2"):
            make_recording(
                unit=unit,
                teacher=teacher,
                date=datetime.datetime(2020, 1, int(unit)),
                audio=f"archives/Yehoshua/yehoshua-{unit}.mp3",
            )

    def test_study_and_marketing_pages_carry_the_dock(self) -> None:
        for path in ("/tanach-study/perakim/yehoshua/1/", "/about/"):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                self.assertIn("data-dock-audio", html)
                self.assertIn("web/css/dock.css", html)
                # The store comes first: dock.js restores from it as it starts
                self.assertLess(
                    html.index("web/js/dock-store.js"), html.index("web/js/dock.js")
                )

    def test_navigation_is_left_alone(self) -> None:
        # The dock restores itself on each page; no page is swapped in by script
        for path in ("/tanach-study/perakim/yehoshua/1/", "/about/"):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                self.assertNotIn("data-page-script", html)
                self.assertNotIn("data-layout", html)

    def test_dock_is_outside_main(self) -> None:
        # Only <main> is swapped on a soft navigation; the dock must survive it
        html = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        main = html.split("<main>")[1].split("</main>")[0]
        self.assertNotIn("data-dock", main)

    def test_recording_carries_what_the_dock_shows(self) -> None:
        html = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        self.assertIn('data-title="Sefer Yehoshua Perek 1"', html)
        self.assertIn('data-teacher="Mr. Eli', html)

    def test_next_perek_link_is_marked_for_autoplay(self) -> None:
        html = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        self.assertIn('href="/tanach-study/perakim/yehoshua/2/" rel="next"', html)

    def test_every_base_template_loads_the_same_dock_scripts(self) -> None:
        # One partial for both bases, in order: tsPrivate before the dock asks the
        # server where to resume, position.js before dock.js moves on at an end
        order = [
            "web/js/private.js",
            "web/js/position.js",
            "web/js/dock-store.js",
            "web/js/dock-prefs.js",
            "web/js/dock-resume.js",
            "web/js/dock.js",
        ]
        for path in ("/tanach-study/perakim/yehoshua/1/", "/about/"):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                where = [html.index(script) for script in order]
                self.assertEqual(where, sorted(where))
                for script in order:
                    self.assertEqual(html.count(script), 1, script)

    def test_dock_offers_start_over_when_it_resumes(self) -> None:
        html = self.client.get("/about/").content.decode()
        self.assertIn("data-dock-resume hidden", html)
        self.assertIn('data-dock-action="restart"', html)

    def test_dock_audio_reports_position_and_readings_do_not_queue(self) -> None:
        html = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        # position.js binds to audio[data-recording]; the dock's is filled in per recording
        self.assertIn('data-dock-audio data-recording=""', html)

    def test_native_players_are_hidden_by_a_head_script_not_removed(self) -> None:
        # Without script the <audio> is still the player; with it, dock.js replaces
        # it by a play button and the class set in <head> hides it before it paints
        for path in ("/tanach-study/perakim/yehoshua/1/", "/about/"):
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                head = html.split("</head>")[0]
                self.assertIn("web/js/dock-boot.js", head)
        page = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        self.assertIn("<audio src=", page)
