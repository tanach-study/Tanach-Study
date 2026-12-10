"""Spec 15: Mishna in a year, Mishna Yomit, own pace, and the podcast importer."""

import datetime
import io
import json
import math
import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.catalog.api import mishna, podcast_import
from tssite.media.api import Recording
from tssite.schedules.api import (
    DayKind,
    Schedule,
    get_track,
    plan_for,
    range_label,
    range_label_he,
    schedule_day,
    year_day,
    year_learning_days,
    year_plan_day,
    yomit_day,
    yomit_file,
    yomit_refs,
)
from tssite.testing import make_recording

D = datetime.date
FEED = Path(__file__).resolve().parent / "test_data" / "dana_feed.xml"
OFF = {"IMPORT_DANA": False}


def berachot(perek: int, part: str = "") -> Recording:
    return make_recording(
        division="mishna",
        segment="zeraim",
        section="berachot",
        section_title="Berachot",
        unit=str(perek),
        part=part,
        audio=f"archives/Mishna/berachot-{perek}{part}.mp3",
    )


class YearPlanTests(TestCase):
    def test_5787_finishes_every_mishna_with_one_daily_number(self) -> None:
        plan = plan_for(5787)
        assert plan is not None
        learning = year_learning_days(5787)
        self.assertEqual((plan.days, len(learning), plan.total), (385, 319, 4187))
        self.assertEqual(plan.count, math.ceil(4187 / 319))
        # the days, each `count` mishnayot, cover the six sedarim exactly once
        covered = [ref for day in learning for ref in (year_day(day) or (plan, []))[1]]
        self.assertEqual(len(covered), plan.total)
        self.assertEqual(len({(r.masechet, r.perek, r.mishna) for r in covered}), 4187)
        last_day = learning[math.ceil(4187 / plan.count) - 1]
        last = (year_day(last_day) or (plan, []))[1]
        self.assertLessEqual(last_day, plan.end)
        self.assertEqual(last[-1].label, "Oktzin 3:12")
        self.assertTrue(all(len(year_day(d) or (plan, [])) for d in learning))

    def test_5788_has_its_own_number(self) -> None:
        plan = plan_for(5788)
        assert plan is not None
        self.assertEqual(plan.days, 355)
        self.assertEqual(plan.count, math.ceil(4187 / plan.learning_days))

    def test_a_frozen_date_has_its_range_in_english_and_hebrew(self) -> None:
        found = year_day(D(2026, 9, 14))  # the first learning day of 5787
        assert found is not None
        _plan, refs = found
        self.assertEqual(range_label(refs), "Berachot 1:1–3:1")
        self.assertEqual(range_label_he(refs), "ברכות א:א – ג:א")

    def test_shabbat_and_yom_tov_rest(self) -> None:
        self.assertEqual(year_plan_day(D(2026, 12, 5)).kind, DayKind.REST)
        rosh_hashana = year_plan_day(D(2026, 9, 13))
        self.assertEqual(rosh_hashana.kind, DayKind.REST)
        self.assertEqual(rosh_hashana.next_day, D(2026, 9, 14))

    def test_every_hebcal_name_maps_to_a_masechet(self) -> None:
        slugs = {m for _s, m in mishna.masechet_slugs()}
        self.assertEqual(set(mishna.ENGLISH_NAMES.values()), slugs)
        self.assertEqual(set(mishna.HEBREW_NAMES), slugs)


class MishnaYomitTests(TestCase):
    def test_nov_19_2026_is_negaim_1_4_to_5(self) -> None:
        self.assertIn("Hebcal", yomit_file().source)
        self.assertEqual(range_label(yomit_refs(D(2026, 11, 19))), "Negaim 1:4–5")

    def test_it_runs_on_shabbat_too(self) -> None:
        self.assertEqual(len(yomit_refs(D(2026, 12, 5))), 2)
        self.assertEqual(yomit_day(D(2026, 12, 5)).kind, DayKind.LEARN)

    def test_the_file_covers_another_year(self) -> None:
        # Regenerate with `manage.py generate_mishna_plans --yomit` when this fails
        self.assertGreaterEqual(
            yomit_file().last, datetime.date.today() + datetime.timedelta(days=365)
        )


class PlaybackTests(TestCase):
    def test_one_recording_of_a_perek_plays_once_and_the_rest_say_coming(self) -> None:
        whole = berachot(1)
        single = berachot(2, "1")
        plan = year_plan_day(D(2026, 9, 14))  # Berachot 1:1-3:1
        self.assertEqual(plan.kind, DayKind.LEARN)
        self.assertEqual(
            [s.recording_ids for s in plan.steps], [(whole.id,), (single.id,)]
        )
        # 2:2-2:8 and 3:1 have no recording yet
        self.assertIn("8 without a recording yet", plan.note)
        self.assertTrue(plan.note.startswith("14 mishnayot today: Berachot 1:1–3:1."))

    def test_own_pace_with_five_a_day_gives_the_next_five(self) -> None:
        # a recording for each of the first 40 mishnayot (Berachot 1:1 on)
        ids = [
            berachot(ref.perek, str(ref.mishna)).id
            for ref in mishna.mishna_sequence()[:40]
        ]
        today = D(2026, 12, 6)  # a Sunday
        own = Schedule.objects.create(
            name="Mine", track="mishna-own", per_day=5, start_date=today
        )
        plan = schedule_day(own, today)
        self.assertEqual([s.recording_ids[0] for s in plan.steps], ids[:5])
        self.assertEqual(
            [
                s.recording_ids[0]
                for s in schedule_day(own, today + datetime.timedelta(1)).steps
            ],
            ids[5:10],
        )
        # own pace skips Shabbat
        self.assertEqual(schedule_day(own, D(2026, 12, 12)).kind, DayKind.REST)
        track = get_track("mishna-own")
        assert track is not None
        self.assertTrue(track.personal)

    def test_a_second_voice_is_not_the_default(self) -> None:
        jesse = berachot(1)
        dana = make_recording(
            division="mishna",
            segment="zeraim",
            section="berachot",
            unit="1",
            series="dana",
            audio="x.mp3",
        )
        refs = mishna.mishna_sequence()[:5]
        self.assertEqual({r.recording_id for r in refs}, {jesse.id})
        self.assertNotIn(dana.id, {r.recording_id for r in refs})


@override_settings(MISHNA_YEAR_PUBLISHED=True)
class YearPageTests(TestCase):
    def get(self, path: str, day: D) -> str:
        moment = datetime.datetime.combine(day, datetime.time(15), datetime.UTC)
        with mock.patch("web.views.mishna._now", return_value=moment):
            response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_the_page_shows_the_math_today_and_the_credit(self) -> None:
        berachot(1)
        html = self.get("/mishna-study/year/", D(2026, 9, 14))
        self.assertIn("4,187 ÷ 319 = 13.13, rounded up", html)
        self.assertIn('14 <bdi lang="he">משניות</bdi> today: Berachot 1:1–3:1', html)
        self.assertIn("ברכות א:א – ג:א", html)
        self.assertIn("recording coming", html)
        self.assertIn("Hebcal.com (CC BY 4.0)", html)
        self.assertIn('href="/mishna-study/year/5788/"', html)

    def test_shabbat_and_another_year(self) -> None:
        self.assertIn(
            "No new mishnayot today", self.get("/mishna-study/year/", D(2026, 12, 5))
        )
        html = self.get("/mishna-study/year/5788/", D(2026, 12, 5))
        self.assertIn("Mishna in a year 5788", html)
        self.assertNotIn("Today ·", html)
        self.assertEqual(self.client.get("/mishna-study/year/5700/").status_code, 404)

    @override_settings(MISHNA_YEAR_PUBLISHED=False)
    def test_unpublished_is_a_404_and_not_seeded(self) -> None:
        self.assertEqual(self.client.get("/mishna-study/year/").status_code, 404)
        out = io.StringIO()
        call_command("seed_featured_schedules", stdout=out)
        self.assertIn("MISHNA_YEAR_PUBLISHED is off", out.getvalue())
        self.assertFalse(Schedule.objects.filter(slug="mishna-5787").exists())


class FakeHebcal:
    def get_json(self, url: str) -> dict[str, object]:
        if "start=2026-09-12" not in url:
            return {"items": []}
        return {
            "items": [
                {
                    "date": "2026-11-19",
                    "category": "mishnayomi",
                    "title": "Negaim 1:4-5",
                },
                {
                    "date": "2026-11-20",
                    "category": "mishnayomi",
                    "title": "Negaim 1:6-2:1",
                },
                {
                    "date": "2026-11-21",
                    "category": "parashat",
                    "title": "Parashat Vayetzei",
                },
            ]
        }


class GenerateTests(SimpleTestCase):
    def test_the_command_writes_the_plan_and_mishna_yomit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plans, yomit = Path(tmp) / "plans.json", Path(tmp) / "yomit.json"
            with (
                mock.patch(
                    "tssite.schedules.hebcal.default_fetcher", return_value=FakeHebcal()
                ),
                mock.patch("tssite.schedules.mishna_plan.PLANS_FILE", plans),
                mock.patch("tssite.schedules.mishna_plan.YOMIT_FILE", yomit),
            ):
                call_command(
                    "generate_mishna_plans",
                    "--first-year=5787",
                    "--last-year=5787",
                    "--recompute",
                    "--yomit",
                    stdout=io.StringIO(),
                )
            written = json.loads(plans.read_text(encoding="utf-8"))
            days = json.loads(yomit.read_text(encoding="utf-8"))["days"]
        self.assertEqual(written["years"]["5787"]["count"], 14)
        self.assertEqual(days["2026-11-19"]["first"], ["negaim", 1, 4])
        self.assertEqual(days["2026-11-20"]["last"], ["negaim", 2, 1])
        self.assertNotIn("2026-11-21", days)


class DanaImportTests(TestCase):
    def run_import(self, *args: str) -> str:
        out = io.StringIO()
        call_command(
            "import_podcast_feed", "--source=dana", f"--file={FEED}", *args, stdout=out
        )
        return out.getvalue()

    def test_dry_run_maps_his_daily_mishna_and_skips_the_rest(self) -> None:
        planned = podcast_import.plan(
            podcast_import.DANA, podcast_import.parse_feed(FEED.read_bytes())
        )
        self.assertEqual(
            [
                (
                    p.reason,
                    p.place.book if p.place else None,
                    p.place.unit if p.place else None,
                    p.place.part if p.place else None,
                )
                for p in planned
            ],
            [
                ("new", "peah", "5", "4"),
                ("new", "peah", "5", "5"),
                ("not this teacher", None, None, None),
                ("no match", None, None, None),
            ],
        )
        out = self.run_import("--dry-run")
        self.assertIn("2 new", out)
        self.assertIn("dry run: nothing written", out)
        self.assertEqual(Recording.objects.count(), 0)

    @override_settings(**OFF)
    def test_with_the_setting_off_nothing_is_written(self) -> None:
        self.assertIn("IMPORT_DANA is off", self.run_import())
        self.assertEqual(Recording.objects.count(), 0)

    @override_settings(IMPORT_DANA=True)
    def test_with_permission_it_writes_once_as_a_second_voice(self) -> None:
        make_recording(division="mishna", segment="zeraim", section="peah", unit="5")
        self.assertIn("created 2", self.run_import())
        self.assertIn("created 0; already there 2", self.run_import())
        dana = Recording.objects.filter(series__slug="dana")
        self.assertEqual(sorted(dana.values_list("part__slug", flat=True)), ["4", "5"])
        first = dana.first()
        assert first is not None
        self.assertEqual(str(first.teacher), "R. Joseph Dana")
        self.assertEqual(first.series.sequence, 900)
