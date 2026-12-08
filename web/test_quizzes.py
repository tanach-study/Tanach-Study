"""Spec 63 (Track D, N17): quizzes on a perek, a sefer or a parasha (J5a),
modern relevance (J5b), credit for outside material (J5d). Only published
quizzes show (C-15); who writes them is D-26."""

import io
import json
import tempfile
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.content.api import (
    Quiz,
    QuizImportError,
    QuizQuestion,
    Status,
    grade,
    import_quizzes,
    parse_quizzes,
)
from tssite.media.api import Recording
from tssite.progress.api import QuizAttempt
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

ON = override_settings(QUIZZES_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)
FIXTURE = Path(__file__).parent / "testdata" / "quiz-shofetim-6.json"
PEREK = "/tanach-study/perakim/shofetim/6/"


def fixture_text(recording: Recording) -> str:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for question in data["questions"]:
        if "recording" in question:
            question["recording"] = recording.pk
    return json.dumps(data)


class ImportTests(TestCase):
    def setUp(self) -> None:
        self.recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )

    def test_the_ten_question_fixture_imports_as_a_draft(self) -> None:
        path = Path(self.enterContext(_tmp())) / "quiz.json"
        path.write_text(fixture_text(self.recording), encoding="utf-8")
        out = io.StringIO()
        call_command("import_quiz", str(path), stdout=out)
        self.assertIn("1 quiz(zes), 10 question(s) as drafts", out.getvalue())
        quiz = Quiz.objects.get()
        self.assertEqual(quiz.status, Status.DRAFT)
        self.assertEqual(quiz.unit, self.recording.part.unit)
        self.assertEqual(quiz.questions.count(), 10)
        first = quiz.questions.first()
        assert first is not None
        self.assertEqual((first.answer, first.at_ms), ([0], 65_000))
        order = quiz.questions.get(kind="order")
        self.assertEqual(order.answer, [])
        self.assertEqual(quiz.questions.filter(modern_relevance=True).count(), 1)

    def test_kinds_are_validated_and_nothing_is_saved_on_a_problem(self) -> None:
        bad = {
            "title": "Bad",
            "sefer": "shofetim",
            "perek": "6",
            "questions": [
                {"kind": "map", "prompt": "Where?", "choices": ["a", "b"], "answer": 0},
                {"kind": "mc", "prompt": "Which?", "choices": ["a", "b"], "answer": 5},
                {"kind": "order", "prompt": "Order", "choices": ["a", "b"]},
                {"kind": "mc", "prompt": "Which?", "choices": ["a", "b"]},
            ],
        }
        with self.assertRaises(QuizImportError) as raised:
            parse_quizzes(json.dumps(bad))
        message = str(raised.exception)
        self.assertIn("questions.0.kind", message)
        self.assertIn("answer must be the index", message)
        self.assertIn("at least 3 events", message)
        self.assertFalse(Quiz.objects.exists())

    def test_an_unknown_perek_or_recording_is_refused(self) -> None:
        quizzes = parse_quizzes(
            json.dumps(
                {
                    "title": "Nowhere",
                    "sefer": "shofetim",
                    "perek": "99",
                    "questions": [
                        {
                            "kind": "mc",
                            "prompt": "Which?",
                            "choices": ["a", "b"],
                            "answer": 0,
                            "recording": 999_999,
                        }
                    ],
                }
            )
        )
        with self.assertRaises(QuizImportError) as raised:
            import_quizzes(quizzes)
        self.assertIn("no perek shofetim 99", str(raised.exception))
        self.assertIn("no recording 999999", str(raised.exception))

    def test_csv(self) -> None:
        text = (
            "title,scope,parasha,kind,prompt,choices,answer,ashkenazi_note,modern_relevance\n"
            "Vayeshev,parasha,vayeshev,mc,Which haftara do we read?,Amos 2:6|Amos 3:1,0,"
            "Many Ashkenazim read the same,no\n"
            "Vayeshev,parasha,vayeshev,order,Order these,Dreams|The pit|Egypt,,,yes\n"
        )
        quizzes = parse_quizzes(text, "quiz.csv")
        self.assertEqual(len(quizzes), 1)
        self.assertEqual(len(quizzes[0].questions), 2)
        report = import_quizzes(quizzes)
        self.assertEqual((report.quizzes, report.questions), (1, 2))
        self.assertTrue(QuizQuestion.objects.get(kind="order").modern_relevance)

    def test_the_command_refuses_a_missing_file(self) -> None:
        with self.assertRaises(CommandError):
            call_command("import_quiz", "/nope.json", stdout=io.StringIO())


def _tmp() -> "tempfile.TemporaryDirectory[str]":
    return tempfile.TemporaryDirectory()


def published_quiz(recording: Recording) -> Quiz:
    import_quizzes(parse_quizzes(fixture_text(recording)))
    quiz = Quiz.objects.get()
    quiz.status = Status.PUBLISHED
    quiz.save()
    return quiz


class OffTests(TestCase):
    def test_off_by_default(self) -> None:
        quiz = published_quiz(make_recording(section="shofetim", unit="6"))
        self.assertEqual(self.client.get("/quizzes/").status_code, 404)
        self.assertEqual(self.client.get(f"/quizzes/{quiz.pk}/").status_code, 404)
        self.assertEqual(
            self.client.post("/accounts/quizzes/attempt/").status_code, 404
        )
        self.assertNotContains(self.client.get(PEREK), "Take the quiz")


@ON
class PageTests(TestCase):
    def setUp(self) -> None:
        self.recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )
        self.quiz = published_quiz(self.recording)

    def test_the_index_lists_only_published_quizzes(self) -> None:
        draft = Quiz.objects.create(
            title="Secret draft", scope="parasha", parasha_slug="x"
        )
        page = self.client.get("/quizzes/")
        self.assertContains(page, "Shofetim 6: Gideon is called")
        self.assertContains(page, f'href="/quizzes/{self.quiz.pk}/"')
        self.assertNotContains(page, "Secret draft")
        self.assertEqual(self.client.get(f"/quizzes/{draft.pk}/").status_code, 404)

    def test_the_quiz_page_has_its_grading_data_and_links_to_the_class(self) -> None:
        page = self.client.get(f"/quizzes/{self.quiz.pk}/")
        self.assertEqual(page.status_code, 200)
        text = page.content.decode()
        self.assertEqual(text.count('data-question="'), 10)
        self.assertIn('id="quiz-grading"', text)
        self.assertIn("quiz.js", text)
        self.assertIn(
            f"/tanach-study/perakim/shofetim/6/?recording={self.recording.pk}&amp;at=760#listen",
            text,
        )
        self.assertIn("Hear it explained: 12:40", text)
        self.assertIn('class="quiz-tag"', text)  # modern relevance
        self.assertIn("Put these in order", text)
        # the same page for everyone: nothing about the visitor
        self.assertNotIn("csrfmiddlewaretoken", text)
        grading = json.loads(
            text.split('id="quiz-grading" type="application/json">')[1].split(
                "</script>"
            )[0]
        )
        order = next(q for q in grading if q["kind"] == "order")
        self.assertEqual(order["answer"], [0, 1, 2, 3])

    def test_put_in_order_is_never_shown_already_in_order(self) -> None:
        text = self.client.get(f"/quizzes/{self.quiz.pk}/").content.decode()
        block = text.split('data-kind="order"')[1].split("data-check")[0]
        indexes = [int(part.split('"')[0]) for part in block.split('data-index="')[1:]]
        self.assertEqual(sorted(indexes), [0, 1, 2, 3])
        self.assertNotEqual(indexes, [0, 1, 2, 3])

    def test_the_perek_page_links_to_its_quiz(self) -> None:
        self.assertContains(self.client.get(PEREK), f'href="/quizzes/{self.quiz.pk}/"')

    def test_signed_in_attempts_are_graded_on_the_server_and_saved(self) -> None:
        user = make_learner("dina")
        self.client.force_login(user)
        first = self.quiz.questions.order_by("sort").first()
        order = self.quiz.questions.get(kind="order")
        assert first is not None

        def attempt(body: object) -> tuple[int, dict[str, object]]:
            response = self.client.post(
                "/accounts/quizzes/attempt/",
                json.dumps(body),
                content_type="application/json",
            )
            return response.status_code, response.json()

        self.assertEqual(
            attempt({"question": first.pk, "answer": [0]}), (200, {"correct": True})
        )
        self.assertEqual(
            attempt({"question": first.pk, "answer": [2]}), (200, {"correct": False})
        )
        self.assertEqual(
            attempt({"question": order.pk, "answer": [0, 1, 2, 3]}),
            (200, {"correct": True}),
        )
        self.assertEqual(
            attempt({"question": order.pk, "answer": [1, 0, 2, 3]}),
            (200, {"correct": False}),
        )
        self.assertEqual(QuizAttempt.objects.filter(user=user).count(), 4)
        self.assertEqual(attempt({"question": first.pk, "answer": "a"})[0], 400)
        self.assertEqual(attempt({"question": 999_999, "answer": [0]})[0], 404)
        self.quiz.status = Status.DRAFT
        self.quiz.save()
        self.assertEqual(attempt({"question": first.pk, "answer": [0]})[0], 404)
        self.client.logout()
        self.assertEqual(attempt({"question": first.pk, "answer": [0]})[0], 401)

    def test_a_custom_question_gives_the_sephardic_answer_and_notes_the_ashkenazi(
        self,
    ) -> None:
        quiz = Quiz.objects.create(
            title="Vayeshev",
            scope="parasha",
            parasha_slug="vayeshev",
            status=Status.PUBLISHED,
        )
        QuizQuestion.objects.create(
            quiz=quiz,
            prompt="Which haftara is read for Vayeshev?",
            choices=["Amos 2:6", "Zechariah 2:14"],
            answer=[0],
            ashkenazi_note="The same haftara, Amos 2:6.",
        )
        page = self.client.get(f"/quizzes/{quiz.pk}/")
        self.assertContains(page, "Answer: Amos 2:6")
        self.assertContains(page, "Ashkenazim: The same haftara")
        self.assertTrue(grade(quiz.questions.get().pk, [0]))
