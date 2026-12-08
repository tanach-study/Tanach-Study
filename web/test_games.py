"""Spec 77 (Track D, N26): games from published quiz questions (J5c) and the
Chidon HaTanach prep track (S19). Both off by default (D-26)."""

import datetime
import json

from django.test import TestCase, override_settings

from tssite.content.api import Quiz, QuizQuestion, Status
from tssite.library.api import Unit
from tssite.media.api import Recording
from tssite.schedules.api import (
    DayKind,
    Schedule,
    all_tracks,
    chidon_units,
    division,
    get_track,
    schedule_day,
    syllabus,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
GAMES = override_settings(GAMES_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)
CHIDON = override_settings(CHIDON_TRACK_ENABLED=True, GAMES_ENABLED=True, **CDN_STORAGE)


def kings(perek: str, book: str = "melachim1", title: str = "Melachim I") -> Recording:
    return make_recording(section=book, section_title=title, unit=perek)


def quiz_on(recording: Recording, title: str) -> Quiz:
    quiz = Quiz.objects.create(
        title=title, unit=recording.part.unit, status=Status.PUBLISHED
    )
    QuizQuestion.objects.create(
        quiz=quiz, kind="who_said", prompt=f"Who said it in {title}?",
        choices=["A", "B", "C"], answer=[1],
    )  # fmt: skip
    QuizQuestion.objects.create(
        quiz=quiz,
        kind="mc",
        prompt=f"Which in {title}?",
        choices=["A", "B"],
        answer=[0],
    )
    QuizQuestion.objects.create(
        quiz=quiz,
        kind="order",
        prompt=f"Order {title}",
        choices=["1", "2", "3"],
        answer=[],
    )
    return quiz


class SyllabusTests(TestCase):
    def test_the_2027_syllabus(self) -> None:
        found = syllabus()
        assert found is not None
        self.assertEqual(found.finals, "2027-05-16")
        self.assertFalse(found.verified)
        middle = division("middle")
        high = division("high")
        assert middle is not None
        assert high is not None
        self.assertEqual(len(middle.perakim_of("shemot")), 30)
        self.assertEqual(middle.perakim_of("shemot")[-1], 40)
        self.assertEqual(middle.perakim_of("melachim1"), tuple(range(1, 23)))
        self.assertEqual(middle.perakim_of("melachim2"), tuple(range(1, 9)))
        self.assertEqual(high.perakim_of("melachim2"), tuple(range(1, 18)))
        self.assertEqual(high.perakim_of("michah"), (4, 5, 6, 7))
        self.assertEqual(middle.perakim_of("amos"), ())

    def test_the_track_is_hidden_while_off(self) -> None:
        self.assertIsNone(get_track("chidon-2027-middle"))
        self.assertNotIn("chidon-2027-middle", [t.key for t in all_tracks()])


@CHIDON
class ChidonTrackTests(TestCase):
    def setUp(self) -> None:
        self.m1 = [kings(str(n)) for n in (2, 1)]
        self.m2_9 = kings("9", "melachim2", "Melachim II")
        self.esther = make_recording(
            division="ketuvim", section="esther", section_title="Esther", unit="1"
        )

    def test_the_syllabus_perakim_with_classes_in_order(self) -> None:
        middle = [u.unit_id for u in chidon_units("middle")]
        units = [self.m1[1], self.m1[0], self.esther]
        self.assertEqual(middle, [r.part.unit_id for r in units])
        high = [u.unit_id for u in chidon_units("high")]
        self.assertIn(self.m2_9.part.unit_id, high)
        self.assertNotIn(self.m2_9.part.unit_id, middle)

    def test_a_learner_can_start_it_and_it_skips_shabbat(self) -> None:
        track = get_track("chidon-2027-middle")
        assert track is not None
        self.assertTrue(track.personal)
        self.assertIn("2027-05-16", track.description)
        own = Schedule.objects.create(
            name="Chidon", track=track.key, per_day=1, start_date=D(2026, 12, 11)
        )
        friday = schedule_day(own, D(2026, 12, 11))
        self.assertEqual(friday.steps[0].unit_id, self.m1[1].part.unit_id)
        self.assertEqual(schedule_day(own, D(2026, 12, 12)).kind, DayKind.REST)
        sunday = schedule_day(own, D(2026, 12, 13))
        self.assertEqual(sunday.steps[0].unit_id, self.m1[0].part.unit_id)

    def test_the_chidon_game_has_only_syllabus_questions(self) -> None:
        quiz_on(self.m1[1], "Melachim I 1")
        quiz_on(
            make_recording(section="shofetim", section_title="Shofetim", unit="6"),
            "Shofetim 6",
        )
        page = self.client.get("/games/who-said/chidon-2027-middle/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Who said it in Melachim I 1?")
        self.assertNotContains(page, "Shofetim 6?")
        self.assertContains(page, "USA Chidon HaTanach syllabus")
        self.assertContains(
            self.client.get("/games/"), "/games/who-said/chidon-2027-middle/"
        )


class OffTests(TestCase):
    def test_off_by_default(self) -> None:
        quiz_on(kings("1"), "Melachim I 1")
        self.assertEqual(self.client.get("/games/").status_code, 404)
        self.assertEqual(self.client.get("/games/who-said/all/").status_code, 404)


@GAMES
class GameTests(TestCase):
    def setUp(self) -> None:
        self.quiz = quiz_on(kings("1"), "Melachim I 1")

    def test_the_games_page_lists_games_with_questions(self) -> None:
        page = self.client.get("/games/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'href="/games/who-said/all/"')
        self.assertContains(page, 'href="/games/order/melachim1/"')
        self.assertContains(page, 'href="/games/speed/all/"')
        self.assertNotContains(page, "chidon-2027")  # the Chidon scopes are off

    def test_a_game_plays_from_data_in_the_page(self) -> None:
        page = self.client.get("/games/speed/all/")
        self.assertEqual(page.status_code, 200)
        text = page.content.decode()
        self.assertIn('data-seconds="120"', text)
        self.assertIn("games/games.js", text)
        data = json.loads(
            text.split('id="game-data" type="application/json">')[1].split("</script>")[
                0
            ]
        )
        self.assertEqual(sorted(q["kind"] for q in data), ["mc", "who_said"])
        self.assertNotIn("csrfmiddlewaretoken", text)

    def test_drafts_unknown_games_and_scopes_are_404(self) -> None:
        self.assertEqual(self.client.get("/games/map/all/").status_code, 404)
        self.assertEqual(self.client.get("/games/who-said/nowhere/").status_code, 404)
        Quiz.objects.update(status=Status.DRAFT)
        self.assertEqual(self.client.get("/games/who-said/all/").status_code, 404)

    def test_a_signed_in_players_answers_are_saved(self) -> None:
        self.client.force_login(make_learner("dina"))
        question = self.quiz.questions.get(kind="who_said")
        response = self.client.post(
            "/accounts/quizzes/attempt/",
            json.dumps({"question": question.pk, "answer": [1]}),
            content_type="application/json",
        )
        self.assertEqual(
            (response.status_code, response.json()), (200, {"correct": True})
        )

    def test_a_whole_sefer_scope_and_a_sefer_quiz(self) -> None:
        Quiz.objects.create(
            title="All of Melachim I",
            scope="sefer",
            book=Unit.objects.get(book__slug="melachim1", slug="1").book,
            status=Status.PUBLISHED,
        ).questions.create(
            kind="who_said",
            prompt="Who built the Mikdash?",
            choices=["Shlomo", "David"],
            answer=[0],
        )
        self.assertContains(
            self.client.get("/games/who-said/melachim1/"), "Who built the Mikdash?"
        )
