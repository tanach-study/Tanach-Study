"""Spec 74's reading practice: the page, an upload scored by a fake scorer,
privacy, limits, our own scorer's alignment, and pruning recordings."""

import datetime
import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.media.api import TeamimReading
from tssite.people.api import Teacher
from tssite.progress.api import (
    FakePracticeStore,
    FakeScorer,
    OwnScorer,
    PendingAudioDeletion,
    ReadingAttempt,
    ScorerUnavailable,
    default_scorer,
    dtw,
    prune_practice_audio,
    words_of,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

ON = override_settings(READING_PRACTICE_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)
PAGE = "/accounts/practice/yehoshua/1/"
WEBM = b"\x1aE\xdf\xa3" + b"\0" * 2000


def reader(first: str, tradition: str) -> Teacher:
    return Teacher.objects.create(
        title="Mr.",
        fname=first,
        lname="Reader",
        short_bio="",
        long_bio="",
        tradition=tradition,
    )


class ScoringTests(TestCase):
    def test_dtw(self) -> None:
        cost, path = dtw([1, 2, 3], [1, 2, 2, 3])
        self.assertEqual(cost, 0)
        self.assertEqual(path[0], (0, 0))
        self.assertEqual(path[-1], (2, 3))

    def test_own_scorer_points_at_the_rushed_word(self) -> None:
        words = ["וַיְהִ֗י", "אַחֲרֵ֛י", "מ֥וֹת", "מֹשֶׁ֖ה"]

        class Aligner:
            def word_durations(self, audio: bytes, words: object) -> list[float]:
                return [0.5, 0.5, 0.1, 0.5] if audio == b"me" else [0.5, 0.5, 0.5, 0.5]

        result = OwnScorer(Aligner()).score(
            b"me", mock.Mock(words=words, reference_audio=b"ref")
        )
        self.assertEqual([w.word for w in result.work_on], ["מ֥וֹת"])
        self.assertIn("longer", result.work_on[0].tip)
        self.assertGreaterEqual(result.score, 55)
        self.assertTrue(result.good)

    def test_the_floor_and_feedback_order(self) -> None:
        score = FakeScorer(value=10, work_on=5).score(
            b"x", mock.Mock(words=list("abcdef"))
        )
        self.assertEqual(score.score, 55)
        self.assertEqual(len(score.work_on), 3)
        feedback = score.feedback()
        self.assertEqual(list(feedback), ["headline", "good", "work_on"])

    def test_no_real_scorer_until_decided(self) -> None:
        with self.assertRaises(ScorerUnavailable):
            default_scorer()
        with (
            override_settings(PRACTICE_SCORER="roborebbe"),
            self.assertRaises(ScorerUnavailable),
        ):
            default_scorer().score(b"", mock.Mock())

    def test_words(self) -> None:
        words = words_of(["וַיְהִ֗י אַחֲרֵ֛י מ֥וֹת מֹשֶׁ֖ה עֶ֣בֶד יְהוָ֑ה׃"])
        self.assertEqual(len(words), 6)
        self.assertEqual(words[0], "וַיְהִ֗י")


@ON
class PracticePageTests(TestCase):
    def setUp(self) -> None:
        recording = make_recording(section="yehoshua", unit="1")
        TeamimReading.objects.create(
            recording=recording, reader=reader("Avi", "ashkenazic"), audio="t/a.mp3"
        )
        TeamimReading.objects.create(
            recording=recording, reader=reader("Sami", "sephardic"), audio="t/s.mp3"
        )
        self.user = make_learner()
        self.client.force_login(self.user)
        self.scorer = FakeScorer()
        self.store = FakePracticeStore()
        for target, value in (
            ("web.views.practice._scorer", mock.Mock(return_value=self.scorer)),
            ("web.views.practice._store", mock.Mock(return_value=self.store)),
        ):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def send(self, **extra: object) -> dict[str, object]:
        data: dict[str, object] = {
            "sefer": "yehoshua",
            "perek": "1",
            "verse_start": "1",
            "verse_end": "2",
            "reference": "sephardi",
            "audio": SimpleUploadedFile(
                "r.webm", WEBM, content_type="audio/webm;codecs=opus"
            ),
        }
        data.update(extra)
        response = self.client.post("/accounts/practice/attempt/", data)
        if response.status_code == 404:
            return {"status": 404}
        body = response.json()
        assert isinstance(body, dict)
        body["status"] = response.status_code
        return body

    def test_page_sephardic_first_and_private(self) -> None:
        page = self.client.get(PAGE)
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page["Cache-Control"])
        html = page.content.decode()
        self.assertLess(html.index("Sami"), html.index("Avi"))
        self.assertIn('lang="he" dir="rtl"', html)
        self.assertContains(page, "data-record")

    def test_upload_scored_with_feedback(self) -> None:
        answer = self.send()
        self.assertEqual(answer["status"], 200)
        self.assertEqual(answer["score"], 86)
        self.assertEqual(answer["headline"], "86: lovely trop!")
        self.assertEqual(len(answer["work_on"]), 3)  # type: ignore[arg-type]
        attempt = ReadingAttempt.objects.get()
        self.assertEqual(
            (attempt.verse_start, attempt.verse_end, attempt.score), (1, 2, 86)
        )
        self.assertEqual(attempt.reference, "sephardi")
        self.assertEqual(self.store.files[attempt.audio_key], WEBM)
        self.assertTrue(attempt.audio_key.startswith(f"practice/{self.user.pk}/"))
        self.assertContains(self.client.get(PAGE), "Your recent tries")

    def test_attempts_are_private(self) -> None:
        self.send()
        self.client.force_login(make_learner("avi"))
        self.assertNotContains(self.client.get(PAGE), "Your recent tries")
        self.client.logout()
        self.assertEqual(self.client.get(PAGE).status_code, 302)
        response = self.client.post("/accounts/practice/attempt/", {})
        self.assertEqual(response.status_code, 401)

    def test_limits(self) -> None:
        with override_settings(PRACTICE_MAX_UPLOAD_BYTES=100):
            self.assertEqual(self.send()["status"], 413)
        bad = SimpleUploadedFile("r.txt", b"hello", content_type="text/plain")
        self.assertEqual(self.send(audio=bad)["status"], 415)
        self.assertEqual(self.send(verse_end="999")["status"], 400)
        with override_settings(PRACTICE_DAILY_LIMIT=1):
            self.send()
            self.assertEqual(self.send()["status"], 429)
        self.assertEqual(self.scorer.calls, [len(WEBM)])

    def test_no_store_means_nothing_kept(self) -> None:
        with mock.patch("web.views.practice._store", return_value=None):
            self.send()
        self.assertEqual(ReadingAttempt.objects.get().audio_key, "")

    def test_scorer_not_ready(self) -> None:
        with mock.patch(
            "web.views.practice._scorer", side_effect=ScorerUnavailable("x")
        ):
            self.assertContains(self.client.get(PAGE), "Scoring isn't switched on yet")
            self.assertEqual(self.send()["status"], 503)
        self.assertFalse(ReadingAttempt.objects.exists())

    @override_settings(READING_PRACTICE_ENABLED=False)
    def test_off_by_default(self) -> None:
        self.assertEqual(self.client.get(PAGE).status_code, 404)
        self.assertEqual(self.send()["status"], 404)


class PruneTests(TestCase):
    def test_old_and_orphaned_recordings_go(self) -> None:
        book = make_recording().part.unit.book
        user = make_learner()
        store = FakePracticeStore({"old": b"1", "new": b"2", "gone": b"3"})
        old = ReadingAttempt.objects.create(
            user=user, book=book, chapter=1, verse_start=1, verse_end=1, audio_key="old"
        )
        ReadingAttempt.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - datetime.timedelta(days=31)
        )
        ReadingAttempt.objects.create(
            user=user, book=book, chapter=1, verse_start=1, verse_end=1, audio_key="new"
        )
        PendingAudioDeletion.objects.create(key="gone")
        report = prune_practice_audio(store, timezone.now())
        self.assertEqual(report.deleted, 2)
        self.assertEqual(list(store.files), ["new"])
        self.assertEqual(ReadingAttempt.objects.filter(audio_key="").count(), 1)
        self.assertFalse(PendingAudioDeletion.objects.exists())

    def test_command_without_a_bucket(self) -> None:
        out = io.StringIO()
        call_command("prune_practice_audio", stdout=out)
        self.assertIn("nothing kept", out.getvalue())
