"""The transcription pipeline (spec 47, first half): one interface, several
transcribers, and the step that stores a result as a hidden machine draft.

    Transcriber.transcribe(job) -> Result

- `FakeTranscriber`: fixed lines, for tests and `--dry-run` style checks.
- `WhisperTranscriber`: faster-whisper on our own machine (ivrit.ai's Hebrew
  Whisper, Apache-2.0, or OpenAI's Whisper). No outside service: it needs a
  model folder that is already on disk (`TRANSCRIBE_WHISPER_MODEL_DIR`), so it
  never downloads a model by itself, and the `faster-whisper` package, which
  is not a dependency of the site (install it on the job host only).
- `SoferTranscriber`: Sofer.ai's API (https://api.sofer.ai/v1/transcriptions/,
  as in their `soferai` client). It refuses to run unless `SOFER_API_KEY` is set
  AND `SOFER_DATA_TERMS_APPROVED` is on: our audio may go to Sofer.ai only after
  Jesse approves their data-use terms and price (D-4, D-5). $1.50 per hour of
  audio (model v1) at the time of writing.

Nothing here makes a transcript public: `store` writes `status=machine`, and a
person publishes from the review screen (C-3).
"""

import importlib
import json
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, cast

import urllib3
from django.conf import settings
from django.db import transaction

from tssite.media.api import Recording
from tssite.transcripts.models import (
    Pipeline,
    Transcript,
    TranscriptSegment,
    TranscriptStatus,
)
from tssite.transcripts.text import language_of, search_form

SOFER_URL = "https://api.sofer.ai/v1/transcriptions/"
SOFER_DOLLARS_PER_HOUR = 1.50
MAX_LINE_MS = 15_000
MIN_LINE_MS = 5_000


class NotConfigured(RuntimeError):
    """A transcriber that may not run here (no key, no model, terms not approved)."""


@dataclass(frozen=True)
class Job:
    recording_id: int
    audio_url: str
    title: str = ""
    # Names and terms the model should expect (the pilot's prompt per sefer)
    prompt: str = ""


@dataclass(frozen=True)
class Line:
    start_ms: int
    end_ms: int
    text: str
    speaker: str = ""


@dataclass(frozen=True)
class Result:
    pipeline: str
    model_version: str
    lines: tuple[Line, ...]
    duration_ms: int | None = None


class Transcriber(Protocol):
    name: str

    def transcribe(self, job: Job) -> Result: ...


# --- Fake -------------------------------------------------------------------


@dataclass
class FakeTranscriber:
    """Three fixed lines per recording; records what it was asked."""

    name: str = Pipeline.FAKE
    seen: list[Job] = field(default_factory=list)

    def transcribe(self, job: Job) -> Result:
        self.seen.append(job)
        return Result(
            pipeline=Pipeline.FAKE,
            model_version="fake-1",
            lines=(
                Line(0, 6000, f"Fake transcript of recording {job.recording_id}."),
                Line(6000, 12_500, "ויהי בימי שפט השפטים"),
                Line(12_500, 20_000, "And Hashem said ה׳ עמך."),
            ),
            duration_ms=20_000,
        )


# --- Words to lines (Sofer.ai and Whisper word timestamps) --------------------


@dataclass(frozen=True)
class Word:
    start_ms: int
    end_ms: int
    text: str
    speaker: str = ""


_SENTENCE_END = (".", "?", "!", ":", "׃")


def lines_from_words(words: Iterable[Word]) -> tuple[Line, ...]:
    """Group timed words into lines of about 5 to 15 seconds, breaking after a
    sentence ends (once 5 s are reached), at 15 s, or when the speaker changes."""
    lines: list[Line] = []
    run: list[Word] = []

    def flush() -> None:
        if run:
            lines.append(
                Line(
                    run[0].start_ms,
                    run[-1].end_ms,
                    " ".join(w.text for w in run),
                    run[0].speaker,
                )
            )
            run.clear()

    for word in words:
        text = word.text.strip()
        if not text:
            continue
        if run and (
            word.speaker != run[0].speaker
            or word.end_ms - run[0].start_ms > MAX_LINE_MS
        ):
            flush()
        run.append(Word(word.start_ms, word.end_ms, text, word.speaker))
        if (
            text.endswith(_SENTENCE_END)
            and run[-1].end_ms - run[0].start_ms >= MIN_LINE_MS
        ):
            flush()
    flush()
    return tuple(lines)


# --- Sofer.ai ---------------------------------------------------------------


class Http(Protocol):
    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]: ...


def urllib3_http(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> tuple[int, bytes]:
    """The real request. Not used in tests."""
    response = urllib3.PoolManager().request(
        method, url, headers=headers, body=body, timeout=60.0
    )
    return response.status, response.data


def _json(data: bytes) -> object:
    return json.loads(data.decode("utf-8")) if data else None


@dataclass
class SoferTranscriber:
    """Sofer.ai: create a transcription from the audio address, wait for it,
    read its word timestamps. Runs only with a key and the D-5 approval."""

    api_key: str
    terms_approved: bool
    http: Http = urllib3_http
    sleep: Callable[[float], None] = time.sleep
    poll_seconds: float = 20.0
    max_polls: int = 360
    model: str = "v1"
    name: str = Pipeline.SOFER

    def _check(self) -> None:
        if not self.api_key:
            raise NotConfigured("Sofer.ai needs SOFER_API_KEY (D-4)")
        if not self.terms_approved:
            raise NotConfigured(
                "Sofer.ai's data-use terms are not approved: set "
                "SOFER_DATA_TERMS_APPROVED only after Jesse's yes (D-5)"
            )

    def _call(self, method: str, url: str, payload: object = None) -> object:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")
        status, data = self.http(method, url, headers, body)
        if status >= 400:
            raise RuntimeError(f"Sofer.ai answered {status} for {method} {url}")
        return _json(data)

    def transcribe(self, job: Job) -> Result:
        self._check()
        created = self._call(
            "POST",
            SOFER_URL,
            {
                "audio_url": job.audio_url,
                "info": {
                    "model": self.model,
                    "primary_language": "en",
                    # Hebrew in Hebrew letters (pesukim stay in Hebrew script)
                    "hebrew_word_format": ["he"],
                    "title": job.title or f"Tanach Study recording {job.recording_id}",
                },
            },
        )
        ident = created if isinstance(created, str) else None
        if isinstance(created, dict):
            ident = str(created.get("id") or created.get("transcription_id") or "")
        if not ident:
            raise RuntimeError("Sofer.ai did not return a transcription id")
        for _ in range(self.max_polls):
            state = self._call("GET", f"{SOFER_URL}{ident}/status")
            status = state.get("status") if isinstance(state, dict) else state
            if status == "COMPLETED":
                break
            if status in ("FAILED", "CANCELLED", "INSUFFICIENT_FUNDS"):
                raise RuntimeError(f"Sofer.ai transcription {ident}: {status}")
            self.sleep(self.poll_seconds)
        else:
            raise RuntimeError(f"Sofer.ai transcription {ident} did not finish")
        done = self._call("GET", f"{SOFER_URL}{ident}")
        stamps = done.get("timestamps") if isinstance(done, dict) else None
        words = [
            Word(
                round(float(s["start"]) * 1000),
                round(float(s["end"]) * 1000),
                str(s.get("word", "")),
                str(s.get("speaker") or ""),
            )
            for s in (stamps if isinstance(stamps, list) else [])
            if isinstance(s, dict) and "start" in s and "end" in s
        ]
        return Result(
            pipeline=Pipeline.SOFER,
            model_version=f"sofer-{self.model}",
            lines=lines_from_words(words),
        )


# --- faster-whisper (ivrit.ai or OpenAI Whisper), on our own machine ---------


class _WhisperSegment(Protocol):
    @property
    def start(self) -> float: ...
    @property
    def end(self) -> float: ...
    @property
    def text(self) -> str: ...


class _WhisperInfo(Protocol):
    @property
    def duration(self) -> float: ...


class _WhisperModel(Protocol):
    def transcribe(
        self,
        audio: object,
        *,
        language: str,
        initial_prompt: str | None,
        vad_filter: bool,
        beam_size: int,
        condition_on_previous_text: bool,
    ) -> tuple[Iterable[_WhisperSegment], _WhisperInfo]: ...


class _WhisperFactory(Protocol):
    def __call__(
        self, model: str, *, device: str, compute_type: str, cpu_threads: int
    ) -> _WhisperModel: ...


def download(url: str, folder: Path) -> Path:
    """Fetch the audio (our own CDN) to a file. Not used in tests."""
    target = folder / "audio"
    response = urllib3.PoolManager().request(
        "GET", url, preload_content=False, timeout=120.0
    )
    if response.status != 200:
        raise RuntimeError(f"the CDN answered {response.status} for {url}")
    with target.open("wb") as handle:
        for chunk in response.stream(1 << 16):
            handle.write(chunk)
    response.release_conn()
    return target


def decode(path: Path) -> object:
    """The audio as 16 kHz mono float samples, decoded by ffmpeg when it is on
    the machine. faster-whisper 1.2.1 decodes with PyAV itself, and newer PyAV
    releases (19.x) fail inside its `decode_audio` (`metadata_errors`), so the
    job host does not depend on which PyAV it has. Without ffmpeg the file path
    goes to faster-whisper as it is."""
    if shutil.which("ffmpeg") is None:
        return str(path)
    raw = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(path),
            "-f",
            "s16le",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout
    numpy = importlib.import_module("numpy")
    samples: object = numpy.frombuffer(raw, numpy.int16).astype(numpy.float32) / 32768.0
    return samples


def load_whisper(model_dir: str, threads: int) -> _WhisperModel:
    """faster-whisper's model from a folder already on disk (never downloaded)."""
    if not model_dir or not Path(model_dir).is_dir():
        raise NotConfigured(
            "faster-whisper needs TRANSCRIBE_WHISPER_MODEL_DIR: a model folder "
            "already on this machine (e.g. ivrit-ai/whisper-large-v3-turbo-ct2)"
        )
    try:
        module = importlib.import_module("faster_whisper")
    except ImportError as error:
        raise NotConfigured(
            "faster-whisper is not installed here (uv pip install faster-whisper "
            "on the job host only)"
        ) from error
    factory = cast("_WhisperFactory", module.WhisperModel)
    return factory(model_dir, device="cpu", compute_type="int8", cpu_threads=threads)


@dataclass
class WhisperTranscriber:
    """faster-whisper, language he (the pilot's setting: Hebrew quotes stay in
    Hebrew script, English comes through as English)."""

    model_dir: str
    pipeline: str = Pipeline.IVRIT
    threads: int = 4
    loader: Callable[[str, int], _WhisperModel] = load_whisper
    fetch: Callable[[str, Path], Path] = download
    decoder: Callable[[Path], object] = decode
    name: str = Pipeline.IVRIT

    def transcribe(self, job: Job) -> Result:
        model = self.loader(self.model_dir, self.threads)
        with tempfile.TemporaryDirectory() as folder:
            audio = self.fetch(job.audio_url, Path(folder))
            segments, info = model.transcribe(
                self.decoder(audio),
                language="he",
                initial_prompt=job.prompt or None,
                vad_filter=True,
                beam_size=5,
                # The pilot's setting: no carried-over text, so one misheard
                # stretch does not repeat through the rest of the class.
                condition_on_previous_text=False,
            )
            lines = tuple(
                Line(
                    round(s.start * 1000), round(s.end * 1000), " ".join(s.text.split())
                )
                for s in segments
                if s.text.strip()
            )
        return Result(
            pipeline=self.pipeline,
            model_version=Path(self.model_dir).name,
            lines=lines,
            duration_ms=round(info.duration * 1000),
        )


def transcriber_for(pipeline: str) -> Transcriber:
    """The transcriber a `--pipeline` names, set up from the settings."""
    if pipeline == Pipeline.FAKE:
        return FakeTranscriber()
    if pipeline == Pipeline.SOFER:
        return SoferTranscriber(
            api_key=settings.SOFER_API_KEY,
            terms_approved=settings.SOFER_DATA_TERMS_APPROVED,
        )
    if pipeline in (Pipeline.IVRIT, Pipeline.WHISPER):
        return WhisperTranscriber(
            model_dir=settings.TRANSCRIBE_WHISPER_MODEL_DIR,
            pipeline=pipeline,
            name=pipeline,
            threads=settings.TRANSCRIBE_THREADS,
        )
    raise NotConfigured(f"no transcriber called {pipeline!r}")


# --- Storing a result --------------------------------------------------------


@dataclass(frozen=True)
class Stored:
    transcript: Transcript | None
    why_not: str = ""


def store(recording: Recording, result: Result, *, replace: bool = False) -> Stored:
    """Save a result as the recording's machine draft. A transcript a person has
    started on (in review or published) is never replaced; another machine draft
    is replaced only with `replace`."""
    existing = Transcript.objects.filter(recording=recording).first()
    if existing is not None and existing.status != TranscriptStatus.MACHINE:
        return Stored(None, f"already {existing.status}; left alone")
    if existing is not None and not replace:
        return Stored(None, "has a machine draft (use --replace)")
    with transaction.atomic():
        transcript = existing or Transcript(recording=recording)
        transcript.pipeline = result.pipeline
        transcript.model_version = result.model_version[:200]
        transcript.status = TranscriptStatus.MACHINE
        transcript.source_key = None
        transcript.duration_ms = result.duration_ms
        transcript.reviewed_by = None
        transcript.reviewed_at = None
        transcript.save()
        transcript.segments.all().delete()
        rows = [
            TranscriptSegment(
                transcript=transcript,
                index=i,
                start_ms=line.start_ms,
                end_ms=max(line.start_ms, line.end_ms),
                text=line.text,
                language=language_of(line.text),
                speaker=line.speaker[:100],
                search_text=search_form(line.text),
            )
            for i, line in enumerate(result.lines)
        ]
        TranscriptSegment.objects.bulk_create(rows, batch_size=500)
        found = {r.language for r in rows}
        transcript.language_mix = "+".join(
            lang for lang in ("en", "he") if lang in found or "mixed" in found
        )
        transcript.save(update_fields=["language_mix", "updated_at"])
    return Stored(transcript)


def estimate_dollars(pipeline: str, seconds: int) -> float:
    """What a run would cost in an outside service (0 on our own machine)."""
    if pipeline == Pipeline.SOFER:
        return round(seconds / 3600 * SOFER_DOLLARS_PER_HOUR, 2)
    return 0.0
