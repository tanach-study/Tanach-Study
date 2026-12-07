"""Spec 33: Sefaria's citation linker on the pages with prose, and the people and
places of a perek linked to Sefaria Topics."""

import io
import json
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from tssite.content.api import PerekSummary, Status
from tssite.library.api import Unit, topics_file, topics_for
from tssite.people.api import Teacher
from tssite.testing import make_recording

PEREK = "/tanach-study/perakim/yehoshua/1/"
STATIC = Path(__file__).parent / "static" / "web" / "js"


def text_block(html: str) -> str:
    start = html.index("data-text-viewer")
    return html[start : html.index("</section>", start)]


class LinkerTests(TestCase):
    def setUp(self) -> None:
        make_recording(section="yehoshua", unit="1")
        PerekSummary.objects.create(
            unit=Unit.objects.get(slug="1"),
            body="Compare Genesis 22:2 and בראשית כב.",
            language="en",
            source_name="Tanach Study",
            status=Status.PUBLISHED,
        )

    def test_it_is_off_until_switched_on(self) -> None:
        response = self.client.get(PEREK)
        self.assertNotContains(response, "linker.v3.js")
        self.assertNotContains(response, "Citations linked by")
        self.assertContains(response, "Compare Genesis 22:2")

    @override_settings(SEFARIA_LINKER_ENABLED=True)
    def test_when_on_the_perek_loads_the_script_then_our_options(self) -> None:
        html = self.client.get(PEREK).content.decode()
        first = html.index('src="https://www.sefaria.org/linker.v3.js"')
        second = html.index("sefaria-linker-init.js")
        self.assertLess(first, second)
        self.assertIn("Citations linked by", html)
        # no inline script of ours, so a strict script-src never needs 'unsafe-inline'
        for script in re.findall(
            r"<script(?![^>]*src=)[^>]*>(.+?)</script>", html, re.S
        ):
            self.assertNotIn("sefaria.link", script)

    @override_settings(SEFARIA_LINKER_ENABLED=True)
    def test_the_hebrew_text_block_is_the_same_with_the_linker_on(self) -> None:
        with_it = text_block(self.client.get(PEREK).content.decode())
        with override_settings(SEFARIA_LINKER_ENABLED=False):
            without = text_block(self.client.get(PEREK).content.decode())
        self.assertEqual(with_it, without)

    def test_the_options_exclude_the_text_and_use_popups(self) -> None:
        source = (STATIC / "sefaria-linker-init.js").read_text(encoding="utf-8")
        self.assertIn("mode: 'popup-click'", source)
        exclude = re.search(r"excludeFromLinking: '([^']*)'", source)
        assert exclude is not None
        self.assertIn("[data-text-viewer]", exclude.group(1))
        self.assertIn("nav", exclude.group(1))
        # the places the prose lives are the ones that are looked at
        whitelist = re.search(r"whitelistSelector: '([^']*)'", source)
        assert whitelist is not None
        for selector in (".summary-card", ".intro-body", ".teacher-bio", ".rail-about"):
            self.assertIn(selector, whitelist.group(1))
        # and the markup has them
        html = self.client.get(PEREK).content.decode()
        self.assertIn(
            'class="summary-card"', html.replace("summary-card ", 'summary-card" ')
        )
        self.assertIn("data-text-viewer", html)

    @override_settings(SEFARIA_LINKER_ENABLED=True)
    def test_it_loads_on_prose_pages_only(self) -> None:
        dan = Teacher.objects.create(
            title="Rabbi", fname="Dan", lname="Cohen", long_bio="He cites Genesis 22:2."
        )
        make_recording(section="yehoshua", unit="1", teacher=dan)
        for url in ("/tanach-study/sefarim/yehoshua/", "/teachers/rabbi-dan-cohen/"):
            self.assertContains(self.client.get(url), "linker.v3.js", msg_prefix=url)
        for url in (
            "/",
            "/library/",
            "/search/?q=moshe",
            "/tanach-study/intros/",
        ):
            response = self.client.get(url)
            self.assertNotContains(response, "linker.v3.js", msg_prefix=url)

    def test_the_report_only_policy_lists_sefaria_and_the_enforced_one_is_unchanged(
        self,
    ) -> None:
        response = self.client.get(PEREK)
        report = response["Content-Security-Policy-Report-Only"]
        enforced = response["Content-Security-Policy"]
        script = next(d for d in report.split("; ") if d.startswith("script-src"))
        connect = next(d for d in report.split("; ") if d.startswith("connect-src"))
        self.assertIn("https://www.sefaria.org", script)
        self.assertIn("https://www.sefaria.org", connect)
        self.assertNotIn("sefaria", enforced)
        self.assertNotIn("script-src", enforced)


class PeoplePlacesTests(TestCase):
    def test_shofetim_6_shows_gideon_from_the_file(self) -> None:
        response = self.client.get("/tanach-study/perakim/shofetim/6/")
        self.assertContains(response, "People and places in this perek")
        self.assertContains(
            response, 'href="https://www.sefaria.org/topics/gideon"', count=1
        )
        self.assertContains(response, '<span lang="he" dir="rtl">גדעון</span>')

    def test_a_perek_without_topics_has_no_block(self) -> None:
        self.assertNotContains(
            self.client.get("/tanach-study/perakim/shofetim/7/"), "People and places"
        )

    def test_a_perek_with_a_class_shows_it_too(self) -> None:
        make_recording(section="yehoshua", unit="2")
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertContains(response, "https://www.sefaria.org/topics/jericho")
        self.assertContains(response, "place")

    def test_at_most_eight_and_people_first(self) -> None:
        entries = [
            {"slug": f"p{i}", "en": f"Place {i}", "he": "", "kind": "place"}
            for i in range(6)
        ] + [
            {"slug": f"w{i}", "en": f"Person {i}", "he": "", "kind": "person"}
            for i in range(6)
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "topics.json"
            path.write_text(json.dumps({"note": "", "perakim": {"x/1": entries}}))
            with mock.patch.object(topics_file, "DATA_FILE", path):
                topics_file.clear_cache()
                found = topics_for("x", "1")
            topics_file.clear_cache()
        self.assertEqual(len(found), 8)
        self.assertEqual([t.kind for t in found], ["person"] * 6 + ["place"] * 2)

    def test_the_shipped_file_is_well_formed(self) -> None:
        data = json.loads(topics_file.DATA_FILE.read_text(encoding="utf-8"))
        for key, entries in data["perakim"].items():
            self.assertRegex(key, r"^[a-z0-9-]+/\d+$")
            self.assertLessEqual(len(entries), 8)
            for entry in entries:
                self.assertIn(entry["kind"], ("person", "place"))
                self.assertTrue(entry["slug"] and entry["en"])


def fake_sefaria() -> Callable[[str], object]:
    links = {
        "ref-topic-links/Judges%206": [
            {"topic": "gideon", "order": {"pr": 5}},
            {"topic": "midian", "order": {"pr": 9}},
            {"topic": "gideon", "order": {"pr": 1}},
            {"topic": "sacrifice", "order": {"pr": 7}},
            {"topic": "joash-father-of-gideon", "order": {}},
        ],
    }
    topics = {
        "gideon": {
            "slug": "gideon",
            "subclass": "person",
            "primaryTitle": {"en": "Gideon", "he": "גדעון"},
        },
        "midian": {"slug": "midian", "primaryTitle": {"en": "Midian", "he": "מדין"}},
        "sacrifice": {"slug": "sacrifice", "primaryTitle": {"en": "Sacrifice"}},
        "joash-father-of-gideon": {
            "slug": "joash-father-of-gideon",
            "subclass": "person",
            "primaryTitle": {"en": "Joash", "he": "יואש"},
        },
    }

    def fetch(path: str) -> object:
        if path.startswith("topics/"):
            return topics.get(path.split("/")[1].split("?")[0], {})
        return links.get(path, [])

    return fetch


class GenerateTopicsTests(TestCase):
    def test_people_and_named_places_in_order_without_repeats(self) -> None:
        data = topics_file.build(
            [("shofetim", "6", "Judges 6"), ("shofetim", "7", "Judges 7")],
            fake_sefaria(),
            frozenset({"midian"}),
        )
        entries = data["perakim"]["shofetim/6"]
        self.assertEqual(
            [(e["slug"], e["kind"]) for e in entries],
            [
                ("gideon", "person"),
                ("joash-father-of-gideon", "person"),
                ("midian", "place"),
            ],
        )
        self.assertEqual(entries[0]["he"], "גדעון")
        self.assertNotIn("shofetim/7", data["perakim"])

    def test_without_a_list_of_places_only_people_are_kept(self) -> None:
        data = topics_file.build([("shofetim", "6", "Judges 6")], fake_sefaria())
        self.assertEqual(
            [e["slug"] for e in data["perakim"]["shofetim/6"]],
            ["gideon", "joash-father-of-gideon"],
        )

    def test_the_command_writes_the_file_from_what_sefaria_says(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "topics.json"
            places = Path(folder) / "places.txt"
            places.write_text("midian\n")
            stdout = io.StringIO()
            with mock.patch(
                "tssite.management.commands.generate_topics.fetch", fake_sefaria()
            ):
                call_command(
                    "generate_topics",
                    "--sefer",
                    "shofetim",
                    "--places",
                    str(places),
                    "--out",
                    str(out),
                    stdout=stdout,
                )
            data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(list(data["perakim"]), ["shofetim/6"])
        self.assertIn("1 perakim with topics", stdout.getvalue())

    def test_an_unknown_sefer_is_refused(self) -> None:
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("generate_topics", "--sefer", "nowhere", stdout=io.StringIO())
