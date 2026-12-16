from django.test import TestCase

from tssite.testing import make_recording


class DockControlsTests(TestCase):
    def test_dock_has_skip_speed_and_sleep_timer(self) -> None:
        make_recording(unit="1", audio="archives/Nach/yehoshua-1.mp3")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, 'data-dock-action="back"')
        self.assertContains(response, 'data-dock-action="forward"')
        self.assertContains(response, "data-dock-speed")
        self.assertContains(response, "data-dock-sleep")
        self.assertContains(response, "web/js/dock-prefs.js")
