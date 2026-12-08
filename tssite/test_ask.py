"""Ask (specs 51 and 52): the tables, the index, retrieval, the checked answer,
the rate limit, the budget cap and the cache. A fake model; no network."""

import datetime
import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.ask.api import (
    LABEL,
    LABEL_HE,
    Answer,
    AskDisabled,
    FakeModel,
    Hit,
    OpenAICompatibleModel,
    ProviderNotConfigured,
    PythonRetriever,
    Question,
    RateLimited,
    Reply,
    Segment,
    TeacherQuestion,
    TranscriptChunk,
    ask,
    check_rate,
    checked,
    flag_answer,
    passages,
    question_hash,
    replace_chunks,
    search_text,
    verses_named,
)
from tssite.ask.api import Passage as P
from tssite.people.api import Teacher
from tssite.testing import make_learner, make_recording

NOW = datetime.datetime(2026, 12, 8, 15, tzinfo=datetime.UTC)
ON: dict[str, object] = {"ASK_ENABLED": True, "ASK_PROVIDER": "fake"}

GIDEON = (
    "Gideon was threshing wheat in a winepress to hide it from the Midianites. "
    "That is what pasuk 6:11 tells us, he was afraid."
)


def teacher(lname: str, tradition: str = "") -> Teacher:
    return Teacher.objects.create(
        title="R.",
        fname="Test",
        lname=lname,
        short_bio="",
        long_bio="",
        tradition=tradition,
    )


def seed_gideon(published: bool = True) -> int:
    recording = make_recording(
        section="shofetim",
        section_title="Shoftim",
        unit="6",
        teacher=teacher("Mizrachi", "sephardic"),
    )
    replace_chunks(
        recording.pk,
        [
            P(0, 40_000, "Introduction to the perek and the Midianite oppression."),
            P(760_000, 800_000, GIDEON),
        ],
        source="test",
        published=published,
    )
    return recording.pk


class NormalizeTests(SimpleTestCase):
    def test_marks_are_stripped_and_finals_folded(self) -> None:
        self.assertEqual(search_text("וַיֹּאמֶר אֱלֹהִים"), "ויאמר אלהימ")
        self.assertEqual(search_text("Gideon, threshing!"), "gideon threshing")

    def test_the_same_question_typed_two_ways_has_one_hash(self) -> None:
        self.assertEqual(
            question_hash("Why was Gideon threshing?"),
            question_hash("  why  was gideon THRESHING "),
        )


class IndexTests(TestCase):
    def test_segments_join_into_timed_passages(self) -> None:
        segments = [
            Segment(start=i * 10, end=i * 10 + 9, text=f"s{i}") for i in range(10)
        ]
        cut = passages(segments, seconds=30)
        self.assertEqual(cut[0].start_ms, 0)
        self.assertEqual(cut[0].end_ms, 39_000)
        self.assertEqual(cut[0].text, "s0 s1 s2 s3")
        self.assertEqual(cut[-1].end_ms, 99_000)

    def test_build_ask_index_reads_pilot_files_and_keeps_them_hidden(self) -> None:
        recording = make_recording(
            section="shofetim",
            unit="6",
            audio_url="https://cdn.tanachstudy.com/archives/shoftim-6.mp3",
        )
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "shoftim-06.json").write_text(
                json.dumps(
                    {
                        "meta": {
                            "book": "shofetim",
                            "perek": 6,
                            "teacher": "R. Mizrachi",
                            "url": "https://cdn.tanachstudy.com/archives/shoftim-6.mp3",
                            "language": "he",
                        },
                        "segments": [
                            {"start": 0, "end": 50, "text": "Gideon in the winepress"},
                            {"start": 50, "end": 60, "text": "the angel speaks"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            Path(folder, "nothing.json").write_text(
                json.dumps({"meta": {"book": "x", "perek": 1}, "segments": []}),
                encoding="utf-8",
            )
            out, err = StringIO(), StringIO()
            call_command("build_ask_index", folder, stdout=out, stderr=err)
        chunks = list(TranscriptChunk.objects.filter(recording=recording))
        self.assertEqual(len(chunks), 2)
        self.assertFalse(any(c.published for c in chunks))
        self.assertEqual(chunks[0].search_text, "gideon in the winepress")
        self.assertIn("no match 1", out.getvalue())
        self.assertIn("nothing.json", err.getvalue())


class MigrationTests(TestCase):
    def test_the_gin_index_exists_only_on_postgresql(self) -> None:
        with connection.cursor() as cursor:
            columns = [
                c.name
                for c in connection.introspection.get_table_description(
                    cursor, "tssite_transcriptchunk"
                )
            ]
            constraints = connection.introspection.get_constraints(
                cursor, "tssite_transcriptchunk"
            )
        on_postgres = connection.vendor == "postgresql"
        self.assertEqual("search_vector" in columns, on_postgres)
        self.assertEqual("ask_chunk_search" in constraints, on_postgres)

    def test_deleting_an_account_wipes_its_question_texts(self) -> None:
        user = make_learner()
        Question.objects.create(user=user, text="my question", normalized_hash="x")
        Question.objects.create(text="someone else's", normalized_hash="y")
        user.delete()
        texts = sorted(Question.objects.values_list("text", flat=True))
        self.assertEqual(texts, ["", "someone else's"])
        self.assertFalse(Question.objects.exclude(user=None).exists())

    def test_a_teacher_question_opens(self) -> None:
        question = Question.objects.create(text="q", normalized_hash="z")
        self.assertEqual(
            TeacherQuestion.objects.create(question=question).status, "open"
        )


class RetrieverTests(TestCase):
    def test_only_published_passages_are_found(self) -> None:
        seed_gideon(published=False)
        self.assertEqual(PythonRetriever().search("Gideon winepress", 5), [])

    def test_best_passage_first_and_sephardic_first_on_a_tie(self) -> None:
        seed_gideon()
        other = make_recording(
            section="shofetim",
            unit="6",
            series="second",
            teacher=teacher("Cohen", "ashkenazic"),
        )
        replace_chunks(other.pk, [P(5_000, 9_000, GIDEON)], source="t", published=True)
        hits = PythonRetriever().search("Why was Gideon threshing in a winepress?", 5)
        self.assertEqual(hits[0].text, GIDEON)
        self.assertEqual(hits[1].text, GIDEON)
        self.assertNotEqual(hits[0].recording_id, other.pk)
        self.assertGreater(hits[0].score, hits[-1].score - 0.0001)

    def test_hebrew_question_matches_without_nikud(self) -> None:
        recording = make_recording(section="shofetim", unit="6")
        replace_chunks(
            recording.pk,
            [P(0, 30_000, "גִּדְעוֹן חֹבֵט חִטִּים בַּגַּת")],
            source="t",
            published=True,
        )
        hits = PythonRetriever().search("למה גדעון חבט חטים בגת?", 3)
        self.assertEqual(len(hits), 1)
        self.assertGreaterEqual(hits[0].score, 0.99)


class CheckTests(SimpleTestCase):
    def test_sentences_without_a_valid_citation_are_dropped(self) -> None:
        body, cited = checked(
            "This is what I think it is: he hid the wheat [c:7]. "
            "He also invented the printing press. "
            "The angel called him a hero. [c:99] "
            "He was afraid of Midian. [c:8]",
            {7, 8},
        )
        self.assertEqual(
            body,
            "This is what I think it is: he hid the wheat. He was afraid of Midian.",
        )
        self.assertEqual(cited, [7, 8])

    def test_no_citation_no_answer(self) -> None:
        self.assertEqual(checked("A confident answer with no source.", {1}), ("", []))

    def test_verses_named_in_a_passage(self) -> None:
        self.assertEqual(verses_named("see 6:11 and verse 12", 6), [(6, 11), (6, 12)])
        self.assertEqual(verses_named("כתוב בפסוק י״א", 6), [(6, 11)])


class CountingModel:
    name = "paid-model"

    def __init__(self, text: str = "", cost: int = 500) -> None:
        self.calls = 0
        self.text = text
        self.cost = cost

    def complete(self, system: str, prompt: str) -> Reply:
        self.calls += 1
        return Reply(
            text=self.text or FakeModel().complete(system, prompt).text,
            model=self.name,
            cost_centicents=self.cost,
        )


@override_settings(**ON)
class AskTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def test_off_by_default(self) -> None:
        with override_settings(ASK_ENABLED=False), self.assertRaises(AskDisabled):
            ask("Why was Gideon threshing in a winepress?", now=NOW)

    def test_answer_cites_every_sentence_and_links_the_minute(self) -> None:
        recording_id = seed_gideon()
        result = ask("Why was Gideon threshing in a winepress?", now=NOW)
        self.assertEqual(result.kind, "answer")
        self.assertEqual(result.label, LABEL)
        self.assertIn("Gideon was threshing wheat in a winepress", result.body)
        listen = result.listen[0]
        self.assertEqual(listen.recording_id, recording_id)
        self.assertEqual(listen.at, "12:40")
        self.assertEqual(
            listen.url, f"/tanach-study/perakim/shofetim/6/?t=760&r={recording_id}"
        )
        self.assertEqual(listen.teacher, "R. Test Mizrachi")
        # J38e: the pasuk the passage names, from our own text
        self.assertEqual(result.verses[0].label, "Judges 6:11")
        self.assertTrue(result.verses[0].hebrew)
        assert result.answer_id is not None
        answer = Answer.objects.get(pk=result.answer_id)
        self.assertEqual(answer.citations[0]["start_ms"], 760_000)
        self.assertEqual(answer.model, "fake")
        self.assertEqual(Question.objects.get().answer_status, "answered")

    def test_no_strong_match_is_no_match(self) -> None:
        seed_gideon()
        result = ask("What is the halacha of muktzeh on Yom Tov?", now=NOW)
        self.assertEqual(result.kind, "no_match")
        self.assertEqual(result.listen, [])
        self.assertEqual(Question.objects.get().answer_status, "no_match")

    def test_hebrew_question_gets_the_hebrew_label(self) -> None:
        recording = make_recording(section="shofetim", unit="6")
        replace_chunks(
            recording.pk,
            [P(0, 30_000, "גדעון חובט חטים בגת כדי להסתיר מפני מדין.")],
            source="t",
            published=True,
        )
        result = ask("למה גדעון חבט חטים בגת?", now=NOW)
        self.assertEqual(result.label, LABEL_HE)

    def test_rate_limit(self) -> None:
        with override_settings(ASK_RATE_LIMIT_PER_HOUR=2):
            ask("one question here", visitor="v1", now=NOW)
            ask("two question here", visitor="v1", now=NOW)
            with self.assertRaises(RateLimited):
                ask("three question here", visitor="v1", now=NOW)
            ask("another visitor", visitor="v2", now=NOW)
            # the next hour starts again
            check_rate("v1", NOW + datetime.timedelta(hours=1))

    def test_budget_cap_stops_the_paid_model_but_keeps_listen_links(self) -> None:
        seed_gideon()
        model = CountingModel(cost=1000)
        with override_settings(ASK_DAILY_BUDGET_CENTS=10):
            first = ask(
                "Why was Gideon threshing in a winepress?", model=model, now=NOW
            )
            second = ask(
                "Gideon threshing wheat winepress Midianites", model=model, now=NOW
            )
        self.assertEqual(first.kind, "answer")
        self.assertEqual(second.kind, "listen")
        self.assertTrue(second.listen)
        self.assertEqual(model.calls, 1)

    def test_no_budget_means_no_paid_call(self) -> None:
        seed_gideon()
        model = CountingModel()
        result = ask("Why was Gideon threshing in a winepress?", model=model, now=NOW)
        self.assertEqual(model.calls, 0)
        self.assertEqual(result.kind, "listen")

    def test_an_unsupported_sentence_never_reaches_the_learner(self) -> None:
        seed_gideon()
        model = CountingModel(text="Gideon was a Roman soldier.", cost=0)
        with override_settings(ASK_DAILY_BUDGET_CENTS=100):
            result = ask(
                "Why was Gideon threshing in a winepress?", model=model, now=NOW
            )
        self.assertEqual(result.kind, "listen")
        self.assertEqual(result.body, "")

    def test_same_question_within_a_week_is_answered_from_the_cache(self) -> None:
        seed_gideon()
        model = CountingModel(cost=1)
        with override_settings(ASK_DAILY_BUDGET_CENTS=100):
            first = ask(
                "Why was Gideon threshing in a winepress?", model=model, now=NOW
            )
            again = ask("why was gideon threshing in a winepress", model=model, now=NOW)
        self.assertEqual(model.calls, 1)
        self.assertTrue(again.cached)
        self.assertEqual(again.body, first.body)
        self.assertEqual(again.listen[0].url, first.listen[0].url)
        self.assertEqual(again.verses, first.verses)

    def test_a_reported_answer_is_not_reused(self) -> None:
        seed_gideon()
        model = CountingModel(cost=1)
        with override_settings(ASK_DAILY_BUDGET_CENTS=100):
            first = ask(
                "Why was Gideon threshing in a winepress?", model=model, now=NOW
            )
            assert first.answer_id is not None
            self.assertTrue(flag_answer(first.answer_id, "wrong"))
            again = ask(
                "Why was Gideon threshing in a winepress?", model=model, now=NOW
            )
        self.assertFalse(again.cached)
        self.assertEqual(model.calls, 2)


class ProviderTests(SimpleTestCase):
    def test_the_real_adapter_will_not_start_without_a_key(self) -> None:
        with self.assertRaises(ProviderNotConfigured):
            OpenAICompatibleModel("", "m", "https://example.invalid", 0, 0)

    def test_fake_model_cites_what_it_was_given(self) -> None:
        reply = FakeModel().complete(
            "s", "Question: q\n\n[c:4] One. Two.\n[c:9] Three."
        )
        self.assertEqual(reply.text, "One. [c:4] Three. [c:9]")

    def test_hit_is_plain_data(self) -> None:
        self.assertEqual(Hit(1, 2, 3, 4, "t", 0.5).score, 0.5)
