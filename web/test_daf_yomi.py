"""Spec 16: Today's daf, R. Joseph Salem's archive, Soffer (gated), own-pace Talmud."""

import datetime
import io
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from hdate.htables import DAF_YOMI_CYCLE_11_START, DAF_YOMI_TOTAL_PAGES

from tssite.catalog.api import podcast_import, salem, talmud
from tssite.media.api import Recording
from tssite.progress.api import mark_learned
from tssite.schedules.api import (
    DayKind,
    Schedule,
    daf_yomi_day,
    follow,
    get_track,
    schedule_day,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
DATA = Path(__file__).resolve().parent / "test_data"


def daf(
    masechet: str, number: int, seder: str = "zeraim", **fields: object
) -> Recording:
    return make_recording(
        division="talmud",
        segment=seder,
        section=masechet,
        section_title=masechet.title(),
        unit=str(number),
        audio=f"archives/Talmud/{masechet}-{number}.mp3",
        **fields,  # type: ignore[arg-type]
    )


class CycleTests(SimpleTestCase):
    def test_nov_19_2026_is_arachin_2(self) -> None:
        masechet, number = talmud.daf_yomi(D(2026, 11, 19))
        self.assertEqual((masechet.slug, number), ("arachin", 2))
        self.assertEqual(talmud.daf_label_he(masechet, number), "ערכין ב")
        self.assertEqual(talmud.daf_label(masechet, number), "Arachin 2")

    def test_the_whole_cycle_maps_to_site_masechtot(self) -> None:
        last: dict[str, int] = {}
        for n in range(DAF_YOMI_TOTAL_PAGES):
            masechet, number = talmud.daf_yomi(
                DAF_YOMI_CYCLE_11_START + datetime.timedelta(n)
            )
            self.assertGreaterEqual(number, 2)
            last[masechet.slug] = max(last.get(masechet.slug, 0), number)
        self.assertEqual(last, {m.slug: m.last_daf for m in talmud.MASECHTOT})

    def test_sefaria_links_every_masechet(self) -> None:
        self.assertEqual(
            talmud.sefaria_link("bava-kamma", 2),
            "https://www.sefaria.org/Bava_Kamma.2a?lang=bi",
        )
        self.assertEqual(
            talmud.sefaria_link("berachot", 5),
            "https://www.sefaria.org/Berakhot.5a?lang=bi",
        )

    def test_the_csp_allows_archive_org_audio_and_not_soundcloud(self) -> None:
        policy = settings.CONTENT_SECURITY_POLICY_REPORT_ONLY
        media = next(d for d in policy.split("; ") if d.startswith("media-src"))
        self.assertEqual(
            media,
            "media-src 'self' https://cdn.tanachstudy.com https://archive.org https://*.archive.org",
        )


@override_settings(**CDN_STORAGE)
class SalemArchiveTests(TestCase):
    def test_dry_run_reports_the_archive(self) -> None:
        out = io.StringIO()
        call_command("import_salem_archive", "--dry-run", stdout=out)
        text = out.getvalue()
        self.assertIn("2311 items, 2311 mapped", text)
        self.assertIn("3 gaps: shabbat 37, shabbat 41, eruvin 41", text)
        self.assertIn("0 unmapped masechtot", text)
        self.assertEqual(Recording.objects.count(), 0)

    def test_every_file_name_comes_from_the_archive(self) -> None:
        items = salem.load().items
        self.assertEqual(len(items), 2311)
        self.assertTrue(all(item.file.endswith(".mp3") for item in items))

    def test_a_real_run_is_idempotent_and_salem_plays_first(self) -> None:
        jesse = daf("berachot", 2)
        sample = salem.ArchiveFile(
            source="test",
            items=[
                salem.Item(
                    id="rabbi-joseph-salem-daf-yomi-berachot-002", file="002.mp3"
                ),
                salem.Item(
                    id="rabbi-joseph-salem-daf-yomi-arachin-002", file="002.mp3"
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "salem.json"
            path.write_text(sample.model_dump_json(), encoding="utf-8")
            with mock.patch("tssite.catalog.salem.DATA_FILE", path):
                out = io.StringIO()
                call_command("import_salem_archive", stdout=out)
                self.assertIn("created 2; already there 0", out.getvalue())
                out = io.StringIO()
                call_command("import_salem_archive", stdout=out)
                self.assertIn("created 0; already there 2", out.getvalue())
        records = talmud.daf_records("zeraim", "berachot", "2")
        self.assertEqual(records[0].series, "salem-archive")
        self.assertEqual(records[1].id, jesse.id)
        page = self.client.get(
            "/talmud-study/dapim/zeraim/berachot/2/"
        ).content.decode()
        self.assertIn(
            "https://archive.org/download/rabbi-joseph-salem-daf-yomi-berachot-002/002.mp3",
            page,
        )
        self.assertLess(
            page.index("archive.org/download"), page.index("berachot-2.mp3")
        )
        # the site's own Talmud feeds leave the archive out
        feed = self.client.get("/feeds/rss/talmud-study").content.decode()
        self.assertNotIn("archive.org", feed)

    def test_unknown_masechet_names_fail_loudly(self) -> None:
        sample = salem.ArchiveFile(
            source="test",
            items=[
                salem.Item(
                    id="rabbi-joseph-salem-daf-yomi-tractate-x-002", file="002.mp3"
                )
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "salem.json"
            path.write_text(sample.model_dump_json(), encoding="utf-8")
            with (
                mock.patch("tssite.catalog.salem.DATA_FILE", path),
                self.assertRaisesMessage(
                    CommandError, "1 unmapped masechtot: tractate-x"
                ),
            ):
                call_command("import_salem_archive", "--dry-run", stdout=io.StringIO())

    def test_refresh_asks_the_archive_only_for_new_items(self) -> None:
        class Fake:
            urls: list[str] = []

            def get_json(self, url: str) -> object:
                self.urls.append(url)
                if "advancedsearch" in url:
                    return {
                        "response": {
                            "docs": [
                                {"identifier": "rabbi-joseph-salem-daf-yomi-yoma-002"},
                                {"identifier": "rabbi-joseph-salem-daf-yomi-yoma-003"},
                                {"identifier": "cu31924032760484"},
                            ]
                        }
                    }
                return {"result": [{"name": "003.png"}, {"name": "003.mp3"}]}

        fake = Fake()
        known = [salem.Item(id="rabbi-joseph-salem-daf-yomi-yoma-002", file="002.mp3")]
        items, missing = salem.refresh(fake, known)
        self.assertEqual([i.file for i in items], ["002.mp3", "003.mp3"])
        self.assertEqual((missing, len(fake.urls)), ([], 2))


@override_settings(**CDN_STORAGE)
class TodayPageTests(TestCase):
    def get(self, query: str) -> str:
        response = self.client.get(f"/talmud-study/today/{query}")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_nov_19_plays_the_salem_recording(self) -> None:
        recording = daf("arachin", 2, seder="kadashim", series="salem-archive")
        html = self.get("?date=2026-11-19")
        self.assertIn("Arachin 2", html)
        self.assertIn("ערכין ב", html)
        self.assertIn(f'data-recording-id="{recording.id}"', html)
        self.assertIn("https://www.sefaria.org/Arakhin.2a?lang=bi", html)
        self.assertIn("Shabbat and Yom Tov included", html)

    def test_a_daf_after_the_archive_says_so_with_the_text_link(self) -> None:
        html = self.get("?date=2026-11-20")  # Arachin 3, nothing recorded
        self.assertIn("Not in the archive yet", html)
        self.assertIn(talmud.SALEM_SHOW, html)
        self.assertIn("Arakhin.3a", html)

    def test_a_daf_inside_the_archive_without_a_recording(self) -> None:
        html = self.get("?date=2020-01-05")  # Berachot 2, the 13th cycle's first day
        self.assertIn("No recording of this daf yet", html)
        self.assertNotIn("Not in the archive yet", html)

    def test_a_bad_date_is_a_404(self) -> None:
        self.assertEqual(
            self.client.get("/talmud-study/today/?date=soon").status_code, 404
        )

    def test_without_a_date_it_is_today_in_new_york(self) -> None:
        moment = datetime.datetime(
            2026, 11, 20, 3, tzinfo=datetime.UTC
        )  # 10 PM Nov 19 NY
        with mock.patch("web.views.talmud._now", return_value=moment):
            self.assertIn("Arachin 2", self.get(""))


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class DafYomiTrackTests(TestCase):
    def test_a_follower_sees_today_s_daf_on_today(self) -> None:
        call_command("seed_featured_schedules", stdout=io.StringIO())
        schedule = Schedule.objects.get(slug="daf-yomi")
        learner = make_learner()
        follow(learner, schedule.id)
        self.client.force_login(learner)
        moment = datetime.datetime(2026, 11, 20, 15, tzinfo=datetime.UTC)  # Arachin 3
        with mock.patch("web.views.today._now", return_value=moment):
            html = self.client.get("/accounts/today/").content.decode()
        self.assertIn("daf is Arachin 3 (ערכין ג): not in the archive yet", html)

    def test_every_day_including_shabbat(self) -> None:
        daf("arachin", 2, seder="kadashim", series="salem-archive")
        plan = daf_yomi_day(D(2026, 11, 19))
        self.assertEqual(plan.kind, DayKind.LEARN)
        self.assertEqual(len(plan.steps), 1)
        shabbat = daf_yomi_day(D(2026, 11, 21))  # Arachin 4, a Shabbat
        self.assertEqual(shabbat.kind, DayKind.LEARN)
        self.assertIn("Arachin 4", shabbat.note)
        self.assertIn("not in the archive yet", shabbat.note)


@override_settings(**GOOGLE_ON)
class OwnPaceTalmudTests(TestCase):
    def test_berachot_a_daf_a_day_and_my_learning(self) -> None:
        ids = [daf("berachot", n).id for n in range(2, 8)]
        track = get_track("talmud-own:berachot")
        assert track is not None
        self.assertEqual((track.unit_kind, track.program), ("daf", "talmud"))
        learner = make_learner()
        start = D(2026, 12, 6)  # a Sunday
        own = Schedule.objects.create(
            owner=learner,
            name="Berachot",
            track="talmud-own:berachot",
            per_day=1,
            start_date=start,
        )
        firsts = [
            schedule_day(own, start + datetime.timedelta(n)).steps[0].recording_ids[0]
            for n in range(3)
        ]
        self.assertEqual(firsts, ids[:3])  # Berachot 2, 3, 4
        mark_learned(
            learner,
            ids[0],
            start,
            datetime.datetime(2026, 12, 6, 12, tzinfo=datetime.UTC),
        )
        self.client.force_login(learner)
        html = self.client.get("/accounts/me/").content.decode()
        self.assertIn("Your Shas", html)
        self.assertIn("1/63 dapim", html)
        self.assertIn('title="Berachot 2 · learned"', html)

    def test_the_picker_offers_a_masechet_and_mishna_at_your_own_pace(self) -> None:
        daf("berachot", 2)
        learner = make_learner()
        self.client.force_login(learner)
        html = self.client.get("/accounts/schedule/new/").content.decode()
        self.assertIn('<option value="talmud-own:berachot"', html)
        self.assertIn('value="mishna-own"', html)
        response = self.client.post(
            "/accounts/schedule/new/",
            {
                "track": "talmud",
                "masechet": "talmud-own:berachot",
                "start_date": "2026-12-06",
                "per_day": "1",
                "timezone": "America/New_York",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Schedule.objects.filter(owner=learner, track="talmud-own:berachot").exists()
        )


class SofferImportTests(TestCase):
    def test_dry_run_keeps_his_daf_items_and_skips_rashi_and_shemirat_halashon(
        self,
    ) -> None:
        planned = podcast_import.plan(
            podcast_import.SOFFER,
            podcast_import.parse_feed((DATA / "soffer_feed.xml").read_bytes()),
        )
        self.assertEqual(
            [(p.reason, p.place.label if p.place else None) for p in planned],
            [
                ("new", "Arachin 2"),
                ("new", "Arachin 3"),
                ("no match", None),
                ("no match", None),
            ],
        )

    @override_settings(IMPORT_SOFFER=False)
    def test_with_the_setting_off_nothing_is_written(self) -> None:
        out = io.StringIO()
        call_command(
            "import_podcast_feed",
            "--source=soffer",
            f"--file={DATA / 'soffer_feed.xml'}",
            stdout=out,
        )
        self.assertIn("IMPORT_SOFFER is off", out.getvalue())
        self.assertEqual(Recording.objects.count(), 0)

    @override_settings(IMPORT_SOFFER=True)
    def test_with_permission_he_is_a_second_voice_after_salem(self) -> None:
        daf("arachin", 2, seder="kadashim", series="salem-archive")
        call_command(
            "import_podcast_feed",
            "--source=soffer",
            f"--file={DATA / 'soffer_feed.xml'}",
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )
        records = talmud.daf_records("kadashim", "arachin", "2")
        self.assertEqual([r.series for r in records], ["salem-archive", "soffer"])
