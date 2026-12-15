from django.test import TestCase

from tssite.testing import make_recording


class PerekPageTests(TestCase):
    def setUp(self) -> None:
        for n in ("1", "2", "3"):
            make_recording(unit=n)

    def test_page_has_both_panels_tabs_and_steps(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertContains(response, 'id="read"')
        self.assertContains(response, 'id="listen"')
        self.assertContains(response, "data-perek-tabs")
        self.assertContains(response, 'rel="prev"')
        self.assertContains(response, 'rel="next"')
        self.assertContains(response, '<h1 class="perek-title">Perek 2</h1>')

    def test_first_perek_has_no_previous_link(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertNotContains(response, 'rel="prev"')
