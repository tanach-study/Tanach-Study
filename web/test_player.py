from django.test import TestCase

from tssite.testing import make_recording


class PlayerControlsTests(TestCase):
    def test_player_has_skip_speed_and_sleep_timer(self) -> None:
        make_recording(unit="1")
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, 'data-seconds="-15"')
        self.assertContains(response, 'data-seconds="15"')
        self.assertContains(response, 'data-action="sleep-timer"')
        self.assertContains(response, 'data-action="change-speed"')
        self.assertContains(response, "web/js/player.js")
