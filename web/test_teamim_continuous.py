"""Spec 35: the continuous טעמים reading, its gaps, its place and the coverage map."""

import json
import re

from django.test import TestCase, override_settings

from tssite.catalog.api import teamim
from tssite.media.api import TeamimReading
from tssite.people.api import Teacher
from tssite.progress.api import ContinuousPlayback
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording


def reader(first: str, tradition: str = "") -> Teacher:
    return Teacher.objects.create(
        title="Mr.",
        fname=first,
        lname="Reader",
        short_bio="",
        long_bio="",
        tradition=tradition,
    )


def nach(
    sefer: str, unit: str, who: Teacher, division: str = "neviim_aharonim"
) -> TeamimReading:
    recording = make_recording(
        division=division,
        section=sefer,
        section_title=sefer.title(),
        unit=unit,
        audio=f"/archives/{sefer}-{unit}.mp3",
    )
    return TeamimReading.objects.create(
        recording=recording,
        reader=who,
        audio=f"/archives/teamim/{sefer}-{unit}-{who.fname}.mp3",
    )


def sequence_json(html: str) -> list[dict[str, object]]:
    found = re.search(r'<script id="teamim-sequence"[^>]*>(.*?)</script>', html, re.S)
    assert found
    data: list[dict[str, object]] = json.loads(found.group(1))
    return data


@override_settings(**CDN_STORAGE)
class SequenceTests(TestCase):
    def setUp(self) -> None:
        self.ashkenazi = reader("Aron", "ashkenazic")
        self.sephardi = reader("Sami", "sephardic")
        nach("yeshayahu", "41", self.ashkenazi)
        nach("yeshayahu", "41", self.sephardi)
        nach("yeshayahu", "42", self.ashkenazi)
        nach("yeshayahu", "43", self.ashkenazi)

    def stops(self, scope: str) -> dict[str, teamim.Stop]:
        return {s.key: s for s in teamim.teamim_sequence(scope)}

    def test_a_sefer_is_every_perek_in_order_with_gaps_where_not_recorded(self) -> None:
        stops = teamim.teamim_sequence("sefer:yeshayahu")
        self.assertEqual(len(stops), 66)
        self.assertEqual(
            [s.key for s in stops][:3], ["yeshayahu/1", "yeshayahu/2", "yeshayahu/3"]
        )
        heard = [s.key for s in stops if s.readings]
        self.assertEqual(heard, ["yeshayahu/41", "yeshayahu/42", "yeshayahu/43"])
        self.assertIsNone(stops[0].reading)

    def test_the_sephardic_reader_comes_first(self) -> None:
        stop = self.stops("sefer:yeshayahu")["yeshayahu/41"]
        self.assertEqual(
            [r.reader for r in stop.readings], ["Mr. Sami Reader", "Mr. Aron Reader"]
        )
        self.assertTrue(
            stop.readings[0].audio_url.startswith("https://cdn.example.com/")
        )

    def test_a_gap_is_a_stop_without_a_reading(self) -> None:
        gap = self.stops("sefer:yirmiyahu")["yirmiyahu/8"]
        self.assertEqual(
            (gap.label, gap.readings, gap.chapters), ("Jeremiah 8", (), ())
        )
        self.assertEqual(gap.url, "/tanach-study/perakim/yirmiyahu/8/")

    def test_scopes(self) -> None:
        self.assertEqual(teamim.valid_scope("all"), "all")
        self.assertEqual(teamim.valid_scope("sefer:amos"), "amos".join(["sefer:", ""]))
        self.assertIsNone(teamim.valid_scope("sefer:nope"))
        self.assertIsNone(teamim.valid_scope("everything"))
        torah = teamim.teamim_sequence("torah")
        self.assertTrue(
            all(
                s.sefer in {"bereshit", "shemot", "vayikra", "bemidbar", "devarim"}
                for s in torah
            )
        )
        self.assertEqual(len(teamim.teamim_sequence("all")), 929 - 187 + len(torah))

    def test_torah_stops_are_the_recorded_parts_and_the_chapters_not_covered(
        self,
    ) -> None:
        recording = make_recording(
            division="torah",
            section="bereshit",
            unit="bereshit",
            part="1",
            audio="/a.mp3",
        )
        recording.part.start_chapter = "1"
        recording.part.start_verse = "1"
        recording.part.end_chapter = "2"
        recording.part.end_verse = "3"
        recording.part.save()
        TeamimReading.objects.create(
            recording=recording, reader=self.sephardi, audio="/t.mp3"
        )
        stops = teamim.teamim_sequence("sefer:bereshit")
        heard = [s for s in stops if s.readings]
        self.assertEqual(len(heard), 1)
        self.assertIn("Genesis · Bereshit · part 1", heard[0].label)
        self.assertEqual(
            heard[0].chapters, (1,)
        )  # chapter 2 is only covered to verse 3
        self.assertEqual(stops[0], heard[0])
        gaps = [s.key for s in stops if not s.readings]
        self.assertEqual(gaps[0], "bereshit/2")
        self.assertEqual(len(gaps), 49)

    def test_a_reading_with_no_file_is_a_gap(self) -> None:
        recording = make_recording(section="yehoshua", unit="3")
        TeamimReading.objects.create(
            recording=recording, reader=self.sephardi, audio=None
        )
        self.assertEqual(self.stops("sefer:yehoshua")["yehoshua/3"].readings, ())


@override_settings(**CDN_STORAGE)
class PageTests(TestCase):
    def setUp(self) -> None:
        who = reader("Sami", "sephardic")
        nach("yeshayahu", "41", who)
        nach("yeshayahu", "43", who)

    def test_the_player_page_has_the_sequence_for_the_scope(self) -> None:
        html = self.client.get(
            "/tanach-study/teamim/?scope=sefer:yeshayahu&start=yeshayahu/41"
        ).content.decode()
        stops = sequence_json(html)
        self.assertEqual(len(stops), 66)
        self.assertEqual(stops[40]["k"], "yeshayahu/41")
        self.assertEqual(stops[41]["r"], [])  # 42 is a gap
        self.assertIn('data-start="yeshayahu/41"', html)
        self.assertIn("2 with a recording", html)
        self.assertIn("64 not recorded yet", html)

    def test_an_unknown_scope_is_all_of_tanach(self) -> None:
        html = self.client.get("/tanach-study/teamim/?scope=bogus").content.decode()
        self.assertEqual(len(sequence_json(html)), 929 - 187 + 187)

    def test_the_page_is_the_same_for_everyone(self) -> None:
        with override_settings(**GOOGLE_ON):
            anonymous = self.client.get("/tanach-study/teamim/?scope=torah").content
            self.client.force_login(make_learner())
            signed_in = self.client.get("/tanach-study/teamim/?scope=torah").content
        self.assertEqual(anonymous, signed_in)

    def test_nothing_recorded_says_so_instead_of_showing_a_player(self) -> None:
        html = self.client.get(
            "/tanach-study/teamim/?scope=sefer:amos"
        ).content.decode()
        self.assertIn('has a <bdi lang="he">טעמים</bdi> recording yet', html)
        self.assertNotIn("data-audio", html)

    def test_the_text_of_a_gap_comes_with_its_teamim(self) -> None:
        response = self.client.get("/tanach-study/teamim/text/yirmiyahu/8/")
        verses = response.json()["verses"]
        self.assertEqual(len(verses), 23)
        self.assertEqual(verses[0]["h"], "א׳")
        self.assertTrue(any("\u0591" <= c <= "\u05af" for c in verses[0]["t"]))
        self.assertEqual(
            self.client.get("/tanach-study/teamim/text/yirmiyahu/99/").status_code, 404
        )
        self.assertEqual(
            self.client.get("/tanach-study/teamim/text/nowhere/1/").status_code, 404
        )

    def test_the_coverage_map_counts_match_the_database(self) -> None:
        html = self.client.get("/tanach-study/teamim/coverage/").content.decode()
        self.assertIn("Nevi'im and Ketuvim: 2 of 742 perakim", html)
        self.assertEqual(len(re.findall(r'class="is-recorded"', html)), 2)
        self.assertEqual(len(re.findall(r'class="is-missing"', html)), 929 - 2)
        self.assertIn("Isaiah", html)
        self.assertIn("2 of 66 · 64 missing", html)
        by_sefer = {c.book.key: c for c in teamim.coverage()}
        self.assertEqual(by_sefer["yeshayahu"].recorded, (41, 43))
        self.assertEqual(by_sefer["yeshayahu"].missing[:2], (1, 2))


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class StateTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.reading = nach("yeshayahu", "41", reader("Sami", "sephardic"))

    def test_signed_out_gets_401(self) -> None:
        self.assertEqual(self.client.get("/accounts/teamim/state/").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/accounts/teamim/state/", {}, content_type="application/json"
            ).status_code,
            401,
        )

    def test_a_place_round_trips_between_two_browsers_and_is_never_cached(self) -> None:
        self.client.force_login(self.learner)
        self.assertEqual(
            self.client.get("/accounts/teamim/state/").json(), {"state": None}
        )
        body = {
            "reading": self.reading.pk,
            "position": 133.4,
            "scope": "sefer:yeshayahu",
        }
        posted = self.client.post(
            "/accounts/teamim/state/", body, content_type="application/json"
        )
        self.assertEqual(posted.status_code, 200)
        other = self.client_class()
        other.force_login(self.learner)
        response = other.get("/accounts/teamim/state/")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(
            response.json()["state"],
            {"reading": self.reading.pk, "position": 133.4, "scope": "sefer:yeshayahu"},
        )
        self.assertEqual(ContinuousPlayback.objects.count(), 1)

    def test_a_save_replaces_the_one_row(self) -> None:
        self.client.force_login(self.learner)
        for position in (10, 20):
            self.client.post(
                "/accounts/teamim/state/",
                {"reading": self.reading.pk, "position": position, "scope": "all"},
                content_type="application/json",
            )
        self.assertEqual(ContinuousPlayback.objects.get().position_seconds, 20)

    def test_bad_requests(self) -> None:
        self.client.force_login(self.learner)
        cases = [
            ({"reading": self.reading.pk, "position": 1, "scope": "bogus"}, 400),
            ({"reading": self.reading.pk, "position": -1, "scope": "all"}, 400),
            (
                {"reading": self.reading.pk, "position": 1, "scope": "all", "extra": 1},
                400,
            ),
            ({"reading": 424242, "position": 1, "scope": "all"}, 404),
        ]
        for body, status in cases:
            with self.subTest(body=body):
                response = self.client.post(
                    "/accounts/teamim/state/", body, content_type="application/json"
                )
                self.assertEqual(response.status_code, status)
        self.assertFalse(ContinuousPlayback.objects.exists())

    def test_one_learner_cannot_see_anothers_place(self) -> None:
        self.client.force_login(self.learner)
        self.client.post(
            "/accounts/teamim/state/",
            {"reading": self.reading.pk, "position": 5, "scope": "all"},
            content_type="application/json",
        )
        self.client.force_login(make_learner("yosef"))
        self.assertEqual(
            self.client.get("/accounts/teamim/state/").json(), {"state": None}
        )


@override_settings(**CDN_STORAGE)
class PerekLinkTests(TestCase):
    def test_a_perek_with_a_reading_offers_to_keep_listening_from_there(self) -> None:
        nach("yeshayahu", "41", reader("Sami", "sephardic"))
        html = self.client.get("/tanach-study/perakim/yeshayahu/41/").content.decode()
        self.assertIn(
            'href="/tanach-study/teamim/?scope=all&amp;start=yeshayahu/41"', html
        )

    def test_a_perek_without_one_does_not(self) -> None:
        make_recording(section="yeshayahu", unit="42", audio="/a.mp3")
        html = self.client.get("/tanach-study/perakim/yeshayahu/42/").content.decode()
        # (the top bar's Listen link is outside <main>)
        self.assertNotIn("/tanach-study/teamim/", html.split("<main", 1)[1])
