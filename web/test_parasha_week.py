"""Spec 14: this week's parasha and haftara, and the daily parasha in six parts."""

import datetime
import io
import itertools
import json
import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.schedules.api import (
    PARASHOT,
    DayKind,
    Schedule,
    daily_plan,
    day_number,
    shabbat_of,
    week_for,
    weeks_file,
)
from tssite.testing import CDN_STORAGE, make_recording

D = datetime.date


def torah(sefer: str, parasha: str, parts: int = 6) -> list[int]:
    return [
        make_recording(
            division="torah",
            section=sefer,
            section_title=sefer.title(),
            unit=parasha,
            unit_title=parasha.replace("-", " ").title(),
            part=str(k),
            audio=f"archives/Torah/{sefer}/{parasha}-{k}.mp3",
        ).id
        for k in range(1, parts + 1)
    ]


class WeeksFileTests(SimpleTestCase):
    def test_the_file_lasts_at_least_another_year(self) -> None:
        # Regenerate with `manage.py generate_parasha_weeks` when this fails
        self.assertGreaterEqual(
            weeks_file().last, datetime.date.today() + datetime.timedelta(days=365)
        )

    def test_every_shabbat_is_in_both_calendars(self) -> None:
        data = weeks_file()
        for weeks in (data.diaspora, data.israel):
            gaps = [
                (a.shabbat, b.shabbat)
                for a, b in itertools.pairwise(weeks)
                if (b.shabbat - a.shabbat).days != 7
            ]
            self.assertEqual(gaps, [])
        self.assertIn("Hebcal", data.source)

    def test_weeks_run_sunday_to_shabbat(self) -> None:
        self.assertEqual(shabbat_of(D(2026, 11, 29)), D(2026, 12, 5))
        self.assertEqual(shabbat_of(D(2026, 12, 5)), D(2026, 12, 5))
        self.assertEqual(
            [day_number(D(2026, 11, 29) + datetime.timedelta(n)) for n in range(7)],
            [1, 2, 3, 4, 5, 6, 7],
        )

    def test_the_sephardic_haftara_is_listed_first(self) -> None:
        week = week_for(D(2026, 11, 16))  # Vayetzei
        assert week is not None
        self.assertEqual(
            week.haftarot,
            [("Sephardim", "Hosea 11:7-12:12"), ("Ashkenazim", "Hosea 12:13-14:10")],
        )
        same = week_for(D(2026, 12, 14))  # Vayigash: one haftara for all
        assert same is not None
        self.assertEqual(same.haftarot, [("", "Ezekiel 37:15-28")])

    def test_doubles_differ_between_the_calendars(self) -> None:
        diaspora = week_for(D(2027, 7, 12))
        israel = week_for(D(2027, 7, 12), "israel")
        assert diaspora is not None
        assert israel is not None
        self.assertEqual(
            diaspora.parashot, [("bemidbar", "hukat"), ("bemidbar", "balak")]
        )
        self.assertEqual(diaspora.name_he, "חקת־בלק")
        self.assertEqual(israel.parashot, [("bemidbar", "balak")])

    def test_a_shabbat_that_is_yom_tov_has_no_parasha(self) -> None:
        week = week_for(D(2027, 4, 20))
        assert week is not None
        self.assertTrue(week.is_holiday)
        self.assertEqual(week.holiday_en, "Pesach Shabbat Chol ha-Moed")


@override_settings(**CDN_STORAGE)
class DailyParashaTests(TestCase):
    def test_vayeshev_in_six_parts_then_review(self) -> None:
        # Vayeshev 5787 is read on Shabbat Dec 5 2026: Sun Nov 29 to Fri Dec 4
        ids = torah("bereshit", "vayeshev")
        for k in range(1, 7):
            plan = daily_plan(D(2026, 11, 28) + datetime.timedelta(days=k))
            self.assertEqual(plan.kind, DayKind.LEARN)
            self.assertEqual([s.recording_ids for s in plan.steps], [(ids[k - 1],)])
        review = daily_plan(D(2026, 12, 5))
        self.assertEqual(review.kind, DayKind.REVIEW)
        self.assertEqual(len(review.steps), 6)
        self.assertIn("Vayeshev", review.note)

    def test_december_13_to_18_2026_is_vayigash(self) -> None:
        # (The spec's example says Vayeshev; Hebcal and hdate both read
        # Vayigash on Dec 19 2026. Vayeshev is the week of Nov 29.)
        ids = torah("bereshit", "vayigash")
        self.assertEqual(daily_plan(D(2026, 12, 15)).steps[0].recording_ids, (ids[2],))
        self.assertEqual(daily_plan(D(2026, 12, 19)).kind, DayKind.REVIEW)

    def test_a_double_plays_part_k_of_both(self) -> None:
        hukat = torah("bemidbar", "hukat")
        balak = torah("bemidbar", "balak")
        plan = daily_plan(D(2027, 7, 13))  # Tuesday: part 3
        self.assertEqual(
            [s.recording_ids for s in plan.steps], [(hukat[2],), (balak[2],)]
        )
        self.assertIn("Double parasha", plan.note)
        israel = daily_plan(D(2027, 7, 13), "israel")
        self.assertEqual([s.recording_ids for s in israel.steps], [(balak[2],)])

    def test_a_parasha_without_six_parts_falls_back_to_the_aliyot(self) -> None:
        torah("bemidbar", "pinehas", parts=3)
        plan = daily_plan(D(2027, 7, 21))  # Wednesday of Pinchas: day 4
        self.assertEqual(plan.steps, ())
        self.assertIn("read the aliyot", plan.note)
        self.assertEqual(len(daily_plan(D(2027, 7, 19)).steps), 1)

    def test_a_holiday_week_rests(self) -> None:
        plan = daily_plan(D(2027, 4, 20))
        self.assertEqual(plan.kind, DayKind.REST)
        assert plan.reason is not None
        self.assertEqual(plan.reason[0], "Pesach Shabbat Chol ha-Moed")
        self.assertTrue(plan.reason[1].startswith("שבת"))

    def test_a_weekday_yom_tov_rests_and_is_caught_up_on_shabbat(self) -> None:
        torah("bemidbar", "naso")
        # Shavuot 5787 is Fri Jun 11 2027 (and Shabbat Jun 12 outside Israel)
        plan = daily_plan(D(2027, 6, 11), "israel")
        self.assertEqual(plan.kind, DayKind.REST)
        self.assertEqual(plan.note, "Catch up on Shabbat.")

    def test_the_track_is_calendar_driven(self) -> None:
        call_command("seed_featured_schedules", stdout=io.StringIO())
        schedule = Schedule.objects.get(slug="daily-parasha")
        self.assertEqual(schedule.track, "parasha-daily")


@override_settings(**CDN_STORAGE)
class ThisWeekPageTests(TestCase):
    def get(self, day: datetime.date, query: str = "") -> str:
        moment = datetime.datetime(
            day.year, day.month, day.day, 17, tzinfo=datetime.UTC
        )
        with mock.patch("web.views.parasha._now", return_value=moment):
            response = self.client.get(f"/parasha-study/this-week/{query}")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_the_week_with_todays_part(self) -> None:
        torah("bereshit", "vayetze")
        make_recording(
            division="parasha",
            segment="rashi",
            section="bereshit",
            unit="vayetze",
            unit_title="Vayetze",
        )
        page = self.get(D(2026, 11, 17))  # Tuesday: part 3
        self.assertIn("Parashat Vayetzei", page)
        self.assertIn('lang="he" dir="rtl">פרשת ויצא', page)
        self.assertLess(page.index("Sephardim:"), page.index("Ashkenazim:"))
        self.assertIn("Today: Vayetze, part 3", page)
        self.assertIn("Parasha Plus", page)
        self.assertIn("/parasha-plus-study/sefarim/rashi/bereshit/", page)
        self.assertIn("Hebcal.com (CC BY 4.0)", page)
        self.assertIn("data-player-controls", page)

    def test_israel(self) -> None:
        page = self.get(D(2027, 7, 12), "?calendar=israel")
        self.assertIn("Parashat Balak", page)
        self.assertIn("<b>Israel</b>", page)
        self.assertIn("Parashat Chukat-Balak", self.get(D(2027, 7, 12)))

    def test_a_holiday_week(self) -> None:
        self.assertIn("No weekly parasha this Shabbat", self.get(D(2027, 4, 20)))


class FakeHebcal:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def get_json(self, url: str) -> dict[str, object]:
        self.urls.append(url)
        israel = "&i=on" in url
        double = {
            "date": "2027-07-17",
            "type": "shabbat",
            "parshaNum": 40 if israel else [39, 40],
            "name": {"en": "Balak" if israel else "Chukat-Balak", "he": "חֻקַּת־בָּלָק"},
            "haftara": "Micah 5:6-6:8",
            "fullkriyah": {"1": {"k": "Numbers", "b": "19:1", "e": "19:17"}},
        }
        holiday = {
            "date": "2027-04-24",
            "type": "holiday",
            "name": {"en": "Pesach Shabbat Chol ha-Moed", "he": "שַׁבָּת"},
        }
        weekday = {"date": "2027-07-15", "type": "weekday", "parshaNum": 40}
        return (
            {"items": [holiday, weekday, double]}
            if "start=2027-01-01" in url
            else {"items": []}
        )


class GenerateTests(SimpleTestCase):
    def test_the_command_writes_both_calendars(self) -> None:
        fake = FakeHebcal()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "weeks.json"
            with (
                mock.patch(
                    "tssite.schedules.hebcal.default_fetcher", return_value=fake
                ),
                mock.patch("tssite.schedules.parasha.WEEKS_FILE", target),
            ):
                call_command(
                    "generate_parasha_weeks",
                    "--first-year=2027",
                    "--last-year=2027",
                    stdout=io.StringIO(),
                )
            data = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(len(fake.urls), 6)  # three windows of a year, twice
        diaspora, israel = data["diaspora"], data["israel"]
        self.assertEqual(diaspora[0]["holiday_en"], "Pesach Shabbat Chol ha-Moed")
        self.assertEqual(
            diaspora[1]["parashot"], [list(PARASHOT[38]), list(PARASHOT[39])]
        )
        self.assertEqual(diaspora[1]["name_he"], "חקת־בלק")
        self.assertEqual(israel[1]["parashot"], [["bemidbar", "balak"]])
        self.assertEqual(diaspora[1]["aliyot"], ["Numbers 19:1-19:17"])
