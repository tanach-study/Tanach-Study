"""Spec 18: the perek page as a hub (summary, tabs, Listen rail)."""

import re

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from tssite.content.api import PerekSummary, Status
from tssite.library.api import Unit
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

PAGE = "/tanach-study/perakim/yehoshua/{}/"


@override_settings(**CDN_STORAGE)
class HubTests(TestCase):
    def get(self, perek: str) -> str:
        response = self.client.get(PAGE.format(perek))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_several_recordings_all_in_the_rail(self) -> None:
        make_recording(unit="5", part="a", audio="a/5a.mp3")
        make_recording(unit="5", part="b", audio="a/5b.mp3")
        html = self.get("5")
        self.assertEqual(html.count("<audio"), 2)
        self.assertIn('data-part-name="a"', html)
        self.assertIn('data-part-name="b"', html)
        self.assertEqual(html.count('class="rail-item"'), 2)
        # nothing is hidden, so choosing another part cannot cut the audio off
        self.assertIsNone(re.search(r'rail-item"[^>]*hidden', html))

    def test_one_recording_has_no_part_label(self) -> None:
        teacher = Teacher.objects.create(
            title="R.", fname="Jesse", lname="Salem", short_bio="", long_bio=""
        )
        make_recording(unit="1", audio="a/1.mp3", teacher=teacher)
        html = self.get("1")
        self.assertEqual(html.count("<audio"), 1)
        self.assertNotIn("Part A", html)
        self.assertIn("Jesse", html)

    def test_tabs_only_for_what_has_content(self) -> None:
        make_recording(unit="1", audio="a/1.mp3")
        html = self.get("1")
        tabs = re.findall(r'role="tab"[^>]*>([^<]+)<', html)
        self.assertEqual(tabs, ["Read", "Listen", "Go further"])
        self.assertIn('aria-selected="true"', html)
        self.assertNotIn(">Watch<", html)

    def test_a_video_adds_the_watch_tab(self) -> None:
        recording = make_recording(unit="1", audio="a/1.mp3")
        recording.video_url = "https://www.youtube.com/watch?v=abc"
        recording.save()
        html = self.get("1")
        self.assertEqual(
            re.findall(r'role="tab"[^>]*>([^<]+)<', html),
            ["Read", "Listen", "Watch", "Go further"],
        )
        self.assertIn('id="watch"', html)
        self.assertIn("https://www.youtube.com/watch?v=abc", html)

    def test_text_only_has_no_rail_and_only_read_and_go_further_tabs(self) -> None:
        html = self.get("2")
        self.assertNotIn("data-listen-rail", html)
        self.assertEqual(
            re.findall(r'role="tab"[^>]*>([^<]+)<', html), ["Read", "Go further"]
        )
        self.assertIn("coming soon", html)

    def test_an_introduction_unit_zero(self) -> None:
        make_recording(unit="0", audio="a/0.mp3")
        html = self.get("0")  # the introduction has its recording and no tab for text
        self.assertIn("data-listen-rail", html)
        self.assertEqual(html.count("<audio"), 1)

    def test_the_summary_comes_first_then_tabs_then_the_hub(self) -> None:
        make_recording(unit="1", audio="a/1.mp3")
        PerekSummary.objects.create(
            unit=Unit.objects.get(slug="1"),
            body="The summary.",
            status=Status.PUBLISHED,
        )
        html = self.get("1")
        order = [
            html.index(x)
            for x in ("data-summary", "data-hub-tabs", 'id="read"', "data-listen-rail")
        ]
        self.assertEqual(order, sorted(order))

    def test_the_script_is_loaded_without_cookies(self) -> None:
        make_recording(unit="1", audio="a/1.mp3")
        response = self.client.get(PAGE.format("1"))
        self.assertContains(response, "web/js/perek.js")
        self.assertContains(response, "web/css/perek.css")
        self.assertNotIn("Set-Cookie", response.headers)

    def test_the_query_count_does_not_grow_with_recordings(self) -> None:
        make_recording(unit="1", part="a", audio="a/1a.mp3")
        with CaptureQueriesContext(connection) as one:
            self.client.get(PAGE.format("1"))
        for part in "bcdef":
            make_recording(unit="1", part=part, audio=f"a/1{part}.mp3")
        with CaptureQueriesContext(connection) as six:
            self.client.get(PAGE.format("1"))
        self.assertEqual(len(one), len(six))
        self.assertLessEqual(len(six), 12)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class SameForEveryoneTests(TestCase):
    def test_signed_in_or_not_the_page_is_identical(self) -> None:
        make_recording(unit="1", audio="a/1.mp3")
        anonymous = self.client.get(PAGE.format("1"))
        self.client.force_login(make_learner())
        self.assertEqual(anonymous.content, self.client.get(PAGE.format("1")).content)
        self.assertNotIn(b"request.user", anonymous.content)
