"""Spec 11: player controls (skip 15 s, remembered speed, sleep timer)."""

from pathlib import Path

from django.conf import settings
from django.template.loader import get_template
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording

TEMPLATES = Path(settings.BASE_DIR) / "web" / "templates"
STATIC = Path(settings.BASE_DIR) / "web" / "static" / "web"
CONTROLS = '{% include "web/partials/player_controls.html" %}'


class PlayerTemplateTests(SimpleTestCase):
    def test_every_player_includes_the_controls(self) -> None:
        for name in [
            "web/partials/audio_player.html",
            "web/partials/combo_player.html",
            "web/partials/teamim_card.html",
            "learner/_today_block.html",
        ]:
            with self.subTest(name):
                source = (TEMPLATES / name).read_text()
                self.assertIn(CONTROLS, source)
                get_template(name)  # and it still compiles

    def test_the_old_speed_only_partial_is_gone(self) -> None:
        self.assertFalse((TEMPLATES / "web/partials/speed_select.html").exists())

    def test_controls_are_labelled_buttons_with_no_inline_script(self) -> None:
        source = (TEMPLATES / "web/partials/player_controls.html").read_text()
        self.assertNotIn("<script", source)
        self.assertNotIn("onclick", source)
        self.assertEqual(source.count('<button type="button"'), 4)
        for label in ["Back 15 seconds", "Forward 15 seconds", "Playback speed"]:
            self.assertIn(f"aria-label=\"{{% translate '{label}' %}}\"", source)

    def test_the_script_keeps_everything_in_the_browser(self) -> None:
        script = (STATIC / "js/player.js").read_text()
        self.assertIn("ts.speed", script)
        self.assertIn("mediaSession", script)
        self.assertNotIn("document.cookie", script)
        self.assertNotIn("fetch(", script)
        self.assertNotIn("XMLHttpRequest", script)


@override_settings(**CDN_STORAGE)
class PlayerPageTests(TestCase):
    def test_a_perek_page_has_the_controls_and_loads_the_script(self) -> None:
        make_recording(unit="1", section="yehoshua", audio="audio/y1.mp3")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "data-player-controls")
        self.assertContains(response, "web/js/player.js")
        self.assertContains(response, "web/css/player.css")
        self.assertNotIn("Set-Cookie", response.headers)


@override_settings(**CDN_STORAGE)
class TeacherAvatarOnAPerekTests(TestCase):
    """A teacher with no photo must not show a broken <img> or its alt text."""

    def test_the_player_shows_initials_when_the_teacher_has_no_photo(self) -> None:
        host = Teacher.objects.create(title="R.", fname="Sample", lname="Teacher")
        make_recording(unit="1", section="yehoshua", teacher=host)
        html = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        self.assertIn('class="teacher-avatar', html)
        self.assertIn(">ST<", html)
        self.assertNotIn("Profile of", html)
        # no <img> without a src in the player
        self.assertNotIn("<img  alt=", html)
        self.assertNotIn("<img alt=", html)

    def test_the_player_still_shows_a_photo_when_the_teacher_has_one(self) -> None:
        host = Teacher.objects.create(
            title="R.",
            fname="Sample",
            lname="Teacher",
            image_url="https://cdn.example.com/teachers/sample.jpg",
        )
        make_recording(unit="1", section="yehoshua", teacher=host)
        html = self.client.get("/tanach-study/perakim/yehoshua/1/").content.decode()
        self.assertIn('src="https://cdn.example.com/teachers/sample.jpg"', html)
        self.assertNotIn("teacher-avatar", html)
