"""Spec 67 (Track E 05): structure overlays over the perek text. Off until D-38
(and D-30 for the sources), STRUCTURE_OVERLAYS_ENABLED."""

import json
import re

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from tssite.content.api import Segment, Status, StructureOverlay, letters, parse_units
from tssite.testing import CDN_STORAGE, make_recording

PAGE = "/tanach-study/perakim/shofetim/6/"
UNITS = [
    {"start_verse": 1, "end_verse": 6, "label": "Oppression"},
    {"start_verse": 7, "end_verse": 10, "label": "The prophet"},
    {"start_verse": 11, "end_verse": 24, "label": "The call"},
    {"start_verse": 25, "end_verse": 32, "label": "The altar", "pair_with": 1},
    {"start_verse": 33, "end_verse": 40, "label": "The fleece", "pair_with": 0},
]


def verses(html: str) -> str:
    return "".join(re.findall(r'<p class="verse".*?</p>', html, re.DOTALL))


@override_settings(STRUCTURE_OVERLAYS_ENABLED=True, **CDN_STORAGE)
class StructureOverlayTests(TestCase):
    def setUp(self) -> None:
        recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6", audio="a/s6.mp3"
        )
        self.unit = recording.part.unit

    def overlay(self, **fields: object) -> StructureOverlay:
        values: dict[str, object] = {
            "unit": self.unit,
            "title": "Chiastic structure",
            "source_name": "Har Etzion VBM",
            "source_url": "https://www.etzion.org.il/en/example",
            "credit": "After Rav Yaakov Medan",
            "units": UNITS,
            "status": Status.PUBLISHED,
        }
        values.update(fields)
        return StructureOverlay.objects.create(**values)

    def test_off_shows_nothing(self) -> None:
        self.overlay()
        with override_settings(STRUCTURE_OVERLAYS_ENABLED=False):
            response = self.client.get(PAGE)
        self.assertNotContains(response, "structures.js")
        self.assertNotContains(response, "Chiastic structure")

    def test_units_and_pairs_land_on_their_verses(self) -> None:
        self.overlay()
        self.overlay(title="A draft", status=Status.DRAFT)
        response = self.client.get(PAGE)
        self.assertContains(response, "structures.js")
        self.assertContains(response, "Chiastic structure (Har Etzion VBM)")
        self.assertNotContains(response, "A draft")
        html = response.content.decode()
        found = re.search(
            r'<script id="structures-data" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        assert found is not None
        data = json.loads(found.group(1))
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["credit"], "After Rav Yaakov Medan")
        segments = data[0]["segments"]
        self.assertEqual(
            [(s["start"], s["end"], s["letter"]) for s in segments],
            [(1, 6, "A"), (7, 10, "B"), (11, 24, "C"), (25, 32, "B'"), (33, 40, "A'")],
        )
        self.assertEqual(segments[4]["base"], "A")

    def test_plain_text_is_unchanged_with_a_structure(self) -> None:
        # Toggle off = the text as drawn; the overlay never alters the verse markup
        plain = verses(self.client.get(PAGE).content.decode())
        self.overlay()
        self.assertEqual(verses(self.client.get(PAGE).content.decode()), plain)
        self.assertNotEqual(plain, "")

    def test_bad_units_are_refused_and_skipped(self) -> None:
        with self.assertRaises(ValueError):
            parse_units([{"start_verse": 5, "end_verse": 2}])
        with self.assertRaises(ValueError):
            parse_units([{"start_verse": 1, "end_verse": 2, "pair_with": 7}])
        with self.assertRaises(ValueError):
            parse_units({"start_verse": 1})
        self.overlay(units=[{"start_verse": 5, "end_verse": 2}])
        response = self.client.get(PAGE)
        self.assertNotContains(response, "structures.js")

    def test_entered_letters_are_kept(self) -> None:
        segments = [
            Segment(start_verse=1, end_verse=2, letter="X"),
            Segment(start_verse=3, end_verse=4),
            Segment(start_verse=5, end_verse=6, pair_with=0),
        ]
        self.assertEqual(letters(segments), ["X", "A", "X'"])

    def test_admin_form_checks_units(self) -> None:
        User.objects.create_superuser("staff", "s@example.invalid", "pw")
        self.client.login(username="staff", password="pw")
        response = self.client.post(
            "/admin/tssite/structureoverlay/add/",
            {
                "unit": self.unit.pk,
                "title": "Bad",
                "source_name": "Herzog",
                "units": json.dumps([{"start_verse": 9, "end_verse": 1}]),
                "status": Status.DRAFT,
                "sort": 0,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(StructureOverlay.objects.exists())
