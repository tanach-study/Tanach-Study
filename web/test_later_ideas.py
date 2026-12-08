"""Spec 80 (Track E 07): the later ideas, each off until its decision.
S28 year in Tanach, J27d pasuk references, J11b linear gloss with the טעמים
playback (D-14), J19g Ask over permitted outside teachers (D-10)."""

import datetime
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings

from tssite.content.api import (
    OutsidePassage,
    PasukReference,
    Status,
    import_references,
    outside_passages,
)
from tssite.library.api import dicta, linear
from tssite.progress.api import (
    LearningDay,
    UnitCompletion,
    is_rest_day,
    recap_ready_on,
    year_bounds,
    year_recap,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

NOW = datetime.datetime(2026, 12, 8, 15, 0, tzinfo=datetime.UTC)


def at(day: datetime.date) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time(15), tzinfo=datetime.UTC)


@override_settings(YEAR_IN_TANACH_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)
class YearInTanachTests(TestCase):
    def setUp(self) -> None:
        patcher = mock.patch("web.views.year._now", return_value=NOW)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_learner("noa")
        r1 = make_recording(section="shofetim", section_title="Shofetim", unit="6")
        r2 = make_recording(section="shofetim", section_title="Shofetim", unit="7")
        start, end = year_bounds(5786)
        self.assertEqual(start, datetime.date(2025, 9, 23))
        self.assertEqual(end, datetime.date(2026, 9, 11))
        for day, unit in (
            (datetime.date(2025, 10, 20), r1.part.unit),
            (datetime.date(2025, 10, 21), r2.part.unit),
            (datetime.date(2026, 3, 2), r1.part.unit),
            # Before the year: not counted
            (datetime.date(2025, 9, 1), r2.part.unit),
        ):
            UnitCompletion.objects.create(
                user=self.user, unit=unit, completed_at=at(day)
            )
            LearningDay.objects.create(
                user=self.user, day=day, listened_seconds=1800, units_learned=1
            )

    def test_recap_counts_the_hebrew_year(self) -> None:
        recap = year_recap(self.user, 5786)
        self.assertEqual(recap.label, "תשפ״ו")
        self.assertEqual(recap.perakim, 3)
        self.assertEqual(recap.different_perakim, 2)
        self.assertEqual(recap.minutes, 90)
        self.assertEqual(recap.days, 3)
        self.assertEqual(recap.best_streak, 2)
        self.assertEqual([b.slug for b in recap.books], ["shofetim"])
        self.assertEqual(recap.books[0].hebrew, "שופטים")

    def test_ready_the_day_after_simchat_torah_never_on_a_rest_day(self) -> None:
        day = recap_ready_on(5786)
        self.assertEqual(day, datetime.date(2026, 10, 5))
        self.assertFalse(is_rest_day(day))
        for year in range(5786, 5800):
            self.assertFalse(is_rest_day(recap_ready_on(year)))

    def test_private_page_and_card(self) -> None:
        self.client.force_login(self.user)
        response = self.client.get("/accounts/year/5786/")
        self.assertContains(response, "שנת תשפ״ו")
        self.assertContains(response, "<strong>2</strong> perakim learned")
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))
        card = self.client.get("/accounts/year/5786/card.svg")
        self.assertEqual(card["Content-Type"], "image/svg+xml; charset=utf-8")
        self.assertIn("תשפ״ו", card.content.decode())
        self.assertNotIn("noa", card.content.decode().lower())

    def test_off_and_out_of_range_are_404(self) -> None:
        self.client.force_login(self.user)
        self.assertEqual(self.client.get("/accounts/year/5790/").status_code, 404)
        self.assertEqual(self.client.get("/accounts/year/5700/").status_code, 404)
        with override_settings(YEAR_IN_TANACH_ENABLED=False):
            self.assertEqual(self.client.get("/accounts/year/5786/").status_code, 404)

    def test_signed_out_is_sent_to_sign_in(self) -> None:
        response = self.client.get("/accounts/year/5786/")
        self.assertEqual(response.status_code, 302)


SEFARIA_ANSWER: dicta.Json = [
    {
        "ref": "Covenant and Conversation, Judges, Gideon 2",
        "anchorRef": "Judges 6:12-14",
        "collectiveTitle": {"en": "Covenant and Conversation"},
        "category": "Quoting Commentary",
    },
    {
        "ref": "Rashi on Judges 6:12:1",
        "anchorRef": "Judges 6:12",
        "collectiveTitle": {"en": "Rashi"},
    },
    {
        "ref": "Covenant and Conversation, Elsewhere",
        "anchorRef": "Judges 7:1",
        "index_title": "Covenant and Conversation",
    },
]


class FakeWorkLinks:
    def work_links(
        self, sefer: str, chapter: int, collection: str
    ) -> list[dicta.WorkLink]:
        return dicta.parse_work_links(SEFARIA_ANSWER, sefer, chapter, collection)


@override_settings(PASUK_REFERENCES_ENABLED=True, **CDN_STORAGE)
class PasukReferenceTests(TestCase):
    PAGE = "/tanach-study/perakim/shofetim/6/"

    def setUp(self) -> None:
        recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )
        self.unit = recording.part.unit

    def test_parser_keeps_one_collection_and_chapter(self) -> None:
        links = dicta.parse_work_links(
            SEFARIA_ANSWER, "shofetim", 6, "Covenant and Conversation"
        )
        self.assertEqual(len(links), 1)
        self.assertEqual((links[0].verse, links[0].verse_end), (12, 14))
        self.assertTrue(links[0].url.startswith("https://www.sefaria.org/Covenant_and"))

    def test_import_then_publish_shows_link_only(self) -> None:
        added = import_references(
            self.unit,
            "shofetim",
            6,
            "Covenant and Conversation",
            {"author": "Rabbi Jonathan Sacks"},
            FakeWorkLinks(),
        )
        self.assertEqual(added, 1)
        self.assertNotContains(self.client.get(self.PAGE), "Discussed elsewhere")
        PasukReference.objects.update(status=Status.PUBLISHED)
        response = self.client.get(self.PAGE)
        self.assertContains(response, "Discussed elsewhere")
        self.assertContains(response, "Pasuk 12–14:")
        self.assertContains(response, "Rabbi Jonathan Sacks")
        with override_settings(PASUK_REFERENCES_ENABLED=False):
            self.assertNotContains(self.client.get(self.PAGE), "Discussed elsewhere")

    def test_import_command_is_off_without_the_fetch_setting(self) -> None:
        from django.core.management import CommandError, call_command

        with self.assertRaises(CommandError):
            call_command("import_pasuk_references", "shofetim", "6")


class LinearFollowTests(TestCase):
    PEREK = "/tanach-study/perakim/yehoshua/2/"

    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, True)
        self.addCleanup(linear.clear_cache)
        linear.clear_cache()
        (self.directory / "yehoshua.json").write_text(
            json.dumps({"2": {"1": [[0, "and-sent"]]}})
        )

    def test_script_only_with_the_flag_and_linear_english(self) -> None:
        on = {"LINEAR_ENGLISH_ENABLED": True, "LINEAR_ENGLISH_DIR": str(self.directory)}
        with override_settings(**on):
            self.assertNotContains(self.client.get(self.PEREK), "linear-follow.js")
        with override_settings(LINEAR_FOLLOW_ENABLED=True, **on):
            response = self.client.get(self.PEREK)
            self.assertContains(response, "linear-follow.js")
            self.assertContains(response, "data-linear-follow")
        with override_settings(LINEAR_FOLLOW_ENABLED=True):
            self.assertNotContains(self.client.get(self.PEREK), "linear-follow.js")


class StubIndex:
    def search(self, query: str, limit: int) -> list[OutsidePassage]:
        return [
            OutsidePassage(
                "alex-israel", "R. Alex Israel", "Gidon", "https://x", 60, "…"
            ),
            OutsidePassage(
                "someone", "Someone", "Not permitted", "https://y", None, "…"
            ),
        ]


class OutsideTeachersTests(TestCase):
    def test_nothing_without_permission(self) -> None:
        self.assertEqual(outside_passages("Gidon", StubIndex()), [])

    @override_settings(ASK_OUTSIDE_TEACHERS=["alex-israel"])
    def test_only_permitted_teachers(self) -> None:
        found = outside_passages("Gidon", StubIndex())
        self.assertEqual([p.teacher_key for p in found], ["alex-israel"])
        self.assertEqual(outside_passages("Gidon"), [])
