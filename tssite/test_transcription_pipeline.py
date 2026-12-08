"""The transcription pipeline (spec 47, first half; Track B N5): the interface,
the fake, Sofer.ai and faster-whisper behind their switches, and the command."""

import io
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.test_transcripts import shofetim_6
from tssite.testing import CDN_STORAGE
from tssite.transcripts.api import (
    FakeTranscriber,
    Job,
    NotConfigured,
    SoferTranscriber,
    Transcript,
    TranscriptStatus,
    WhisperTranscriber,
    Word,
    lines_from_words,
    search_transcripts,
    store,
)


class WordsToLinesTests(SimpleTestCase):
    def test_breaks_after_a_sentence_once_five_seconds_are_reached(self) -> None:
        words = [
            Word(0, 1000, "Gideon"),
            Word(1000, 2000, "threshes."),  # too short to end a line
            Word(2000, 5500, "wheat."),
            Word(5500, 6000, "וַיֹּאמֶר"),
        ]
        lines = lines_from_words(words)
        self.assertEqual(
            [line.text for line in lines], ["Gideon threshes. wheat.", "וַיֹּאמֶר"]
        )
        self.assertEqual((lines[0].start_ms, lines[0].end_ms), (0, 5500))

    def test_never_longer_than_fifteen_seconds_and_splits_on_speaker(self) -> None:
        words = [Word(i * 1000, i * 1000 + 900, f"w{i}") for i in range(20)]
        lines = lines_from_words(words)
        self.assertTrue(all(line.end_ms - line.start_ms <= 15_000 for line in lines))
        two = lines_from_words([Word(0, 500, "a", "1"), Word(500, 900, "b", "2")])
        self.assertEqual(len(two), 2)


@dataclass
class FakeHttp:
    """Sofer.ai's three calls, as their client makes them."""

    statuses: list[str]
    calls: list[tuple[str, str, dict[str, str], object]]

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        payload = json.loads(body) if body else None
        self.calls.append((method, url, headers, payload))
        if method == "POST":
            return 200, b'"6b1e0f1c-0000-4000-8000-000000000001"'
        if url.endswith("/status"):
            return 200, json.dumps({"status": self.statuses.pop(0)}).encode()
        return 200, json.dumps(
            {
                "text": "...",
                "timestamps": [
                    {"word": "Gideon", "start": 0.5, "end": 1.0},
                    {"word": "בַּגַּת.", "start": 1.0, "end": 6.0},
                    {"word": "Next", "start": 6.2, "end": 6.5},
                ],
                "info": {},
            }
        ).encode()


class SoferTests(SimpleTestCase):
    def job(self) -> Job:
        return Job(7, "https://cdn.example.com/a.mp3", title="Shofetim 6")

    def test_refuses_without_a_key_or_the_terms(self) -> None:
        http = FakeHttp([], [])
        with self.assertRaisesMessage(NotConfigured, "SOFER_API_KEY"):
            SoferTranscriber("", True, http=http).transcribe(self.job())
        with self.assertRaisesMessage(NotConfigured, "D-5"):
            SoferTranscriber("key", False, http=http).transcribe(self.job())
        self.assertEqual(http.calls, [])

    def test_creates_waits_and_reads_the_words(self) -> None:
        http = FakeHttp(["PROCESSING", "COMPLETED"], [])
        waits: list[float] = []
        result = SoferTranscriber(
            "key", True, http=http, sleep=waits.append
        ).transcribe(self.job())
        method, url, headers, payload = http.calls[0]
        self.assertEqual(
            (method, url), ("POST", "https://api.sofer.ai/v1/transcriptions/")
        )
        self.assertEqual(headers["Authorization"], "Bearer key")
        assert isinstance(payload, dict)
        self.assertEqual(payload["audio_url"], "https://cdn.example.com/a.mp3")
        self.assertEqual(payload["info"]["hebrew_word_format"], ["he"])
        self.assertEqual(len(waits), 1)
        self.assertEqual([line.text for line in result.lines], ["Gideon בַּגַּת.", "Next"])
        self.assertEqual(result.pipeline, "sofer")

    def test_a_failed_job_is_an_error(self) -> None:
        http = FakeHttp(["FAILED"], [])
        with self.assertRaisesMessage(RuntimeError, "FAILED"):
            SoferTranscriber("key", True, http=http, sleep=lambda _s: None).transcribe(
                self.job()
            )


@dataclass(frozen=True)
class _Seg:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class _Info:
    duration: float


class _Model:
    def __init__(self) -> None:
        self.asked: list[tuple[object, str, str | None, bool]] = []

    def transcribe(
        self,
        audio: object,
        *,
        language: str,
        initial_prompt: str | None,
        vad_filter: bool,
        beam_size: int,
        condition_on_previous_text: bool,
    ) -> tuple[Iterable[_Seg], _Info]:
        self.asked.append((audio, language, initial_prompt, condition_on_previous_text))
        return [
            _Seg(0.0, 4.2, " ויהי "),
            _Seg(4.2, 9.0, "  "),
            _Seg(9.0, 12.5, "So"),
        ], _Info(12.5)


class WhisperTests(SimpleTestCase):
    def test_runs_a_local_model_on_the_downloaded_audio(self) -> None:
        model = _Model()
        fetched: list[str] = []

        def fetch(url: str, folder: Path) -> Path:
            fetched.append(url)
            return folder / "audio"

        transcriber = WhisperTranscriber(
            "/models/whisper-large-v3-turbo-ct2",
            loader=lambda _p, _t: model,
            fetch=fetch,
            decoder=lambda path: f"decoded:{path.name}",
        )
        result = transcriber.transcribe(
            Job(1, "https://cdn.example.com/a.mp3", prompt="גדעון")
        )
        self.assertEqual(fetched, ["https://cdn.example.com/a.mp3"])
        self.assertEqual(model.asked[0], ("decoded:audio", "he", "גדעון", False))
        self.assertEqual([line.text for line in result.lines], ["ויהי", "So"])
        self.assertEqual((result.pipeline, result.duration_ms), ("ivrit", 12_500))
        self.assertEqual(result.model_version, "whisper-large-v3-turbo-ct2")

    def test_without_a_model_folder_it_refuses(self) -> None:
        with self.assertRaisesMessage(NotConfigured, "TRANSCRIBE_WHISPER_MODEL_DIR"):
            WhisperTranscriber("").transcribe(Job(1, "https://cdn.example.com/a.mp3"))


@override_settings(**CDN_STORAGE)
class StoreAndCommandTests(TestCase):
    def setUp(self) -> None:
        self.recording = shofetim_6()

    def run_command(self, *args: str) -> str:
        out = io.StringIO()
        call_command("transcribe", *args, stdout=out, stderr=io.StringIO())
        return out.getvalue()

    def test_the_fake_writes_a_hidden_machine_draft(self) -> None:
        out = self.run_command(
            "--recording", str(self.recording.id), "--pipeline", "fake"
        )
        self.assertIn("1 transcribed", out)
        transcript = Transcript.objects.get(recording=self.recording)
        self.assertEqual(transcript.status, TranscriptStatus.MACHINE)
        self.assertEqual(transcript.pipeline, "fake")
        self.assertEqual(transcript.segments.count(), 3)
        self.assertEqual(transcript.language_mix, "en+he")
        # Nothing is visible to the public until it is published
        self.assertEqual(search_transcripts("Fake transcript"), [])
        with self.settings(TRANSCRIPT_PLAYER_ENABLED=True):
            response = self.client.get(f"/transcripts/{self.recording.id}.json")
        self.assertEqual(response.status_code, 404)

    def test_a_reviewed_transcript_is_never_replaced(self) -> None:
        fake = FakeTranscriber()
        result = fake.transcribe(Job(self.recording.id, "x"))
        self.assertIsNotNone(store(self.recording, result).transcript)
        self.assertIn("--replace", store(self.recording, result).why_not)
        self.assertIsNotNone(store(self.recording, result, replace=True).transcript)
        Transcript.objects.update(status=TranscriptStatus.PUBLISHED)
        self.assertIn(
            "already published", store(self.recording, result, replace=True).why_not
        )

    def test_by_sefer_and_dry_run_calls_nothing(self) -> None:
        self.recording.duration_seconds = 3600
        self.recording.save()
        out = self.run_command(
            "--sefer", "shofetim", "--pipeline", "sofer", "--dry-run"
        )
        self.assertIn("1 recordings, 1.0 h known", out)
        self.assertIn("about $1.50 with sofer", out)
        self.assertFalse(Transcript.objects.exists())

    def test_sofer_without_the_approval_stops_before_any_call(self) -> None:
        with self.assertRaisesMessage(CommandError, "SOFER_API_KEY"):
            self.run_command(
                "--recording", str(self.recording.id), "--pipeline", "sofer"
            )
        with (
            self.settings(SOFER_API_KEY="k", SOFER_DATA_TERMS_APPROVED=False),
            self.assertRaisesMessage(CommandError, "D-5"),
        ):
            self.run_command(
                "--recording", str(self.recording.id), "--pipeline", "sofer"
            )

    def test_whisper_without_a_model_stops(self) -> None:
        with self.assertRaisesMessage(CommandError, "TRANSCRIBE_WHISPER_MODEL_DIR"):
            self.run_command("--recording", str(self.recording.id))

    def test_needs_a_choice_of_recordings(self) -> None:
        with self.assertRaisesMessage(CommandError, "--recording"):
            self.run_command("--pipeline", "fake")
