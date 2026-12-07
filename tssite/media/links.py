"""Check that the audio and video links of the recordings still load.

Read-only: it never writes to the database or the bucket. The network is
reached through a `Fetcher`, so tests use a fake one and CI needs no network.
"""

import csv
import datetime
import io
import json
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import urllib3

from tssite.core.files import cdn_url, file_url
from tssite.media.models import Recording

Kind = Literal["audio", "video", "page"]
Outcome = Literal["ok", "broken", "unreachable", "missing"]

USER_AGENT = "TanachStudy-link-check/1.0 (+https://tanachstudy.com)"


@dataclass(frozen=True)
class Target:
    """One link to check."""

    recording_id: int | None
    corpus: str
    book: str
    unit: str
    part: str
    teacher: str
    kind: Kind
    url: str


@dataclass(frozen=True)
class Response:
    status: int


@dataclass(frozen=True)
class LinkCheck:
    """The result of checking one link."""

    target: Target
    outcome: Outcome
    status: int | None
    error: str
    checked_at: datetime.datetime

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"


class Fetcher(Protocol):
    def request(
        self, method: str, url: str, headers: dict[str, str], timeout: float
    ) -> Response:
        """Send one request; raise OSError (or a subclass) if it cannot."""
        ...


class Urllib3Fetcher:
    """The real fetcher: no redirects followed past 3, no retries, no body read."""

    def __init__(self) -> None:
        self._pool = urllib3.PoolManager(
            headers={"User-Agent": USER_AGENT}, retries=urllib3.Retry(0, redirect=3)
        )

    def request(
        self, method: str, url: str, headers: dict[str, str], timeout: float
    ) -> Response:
        try:
            response = self._pool.request(
                method, url, headers=headers, timeout=timeout, preload_content=False
            )
        except urllib3.exceptions.HTTPError as error:
            raise OSError(str(error)) from error
        response.release_conn()
        return Response(status=response.status)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def check_link(target: Target, fetcher: Fetcher, timeout: float) -> LinkCheck:
    """HEAD the link; servers that refuse HEAD (403, 405) get a one-byte GET."""
    if not target.url:
        return LinkCheck(target, "missing", None, "no file or URL", _now())
    try:
        status = fetcher.request("HEAD", target.url, {}, timeout).status
        if status in (403, 405):
            status = fetcher.request(
                "GET", target.url, {"Range": "bytes=0-0"}, timeout
            ).status
    except OSError as error:
        return LinkCheck(target, "unreachable", None, str(error) or "error", _now())
    outcome: Outcome = "ok" if 200 <= status < 400 else "broken"
    return LinkCheck(target, outcome, status, "", _now())


def recording_targets(
    corpus: str | None = None, limit: int | None = None
) -> list[Target]:
    """A target per recording's audio (and per video, when it has one)."""
    rows = Recording.objects.select_related(
        "part__unit__book__group", "teacher"
    ).order_by("part__unit__book__group__corpus_id", "id")
    if corpus:
        rows = rows.filter(part__unit__book__group__corpus_id=corpus)
    if limit:
        rows = rows[:limit]
    targets: list[Target] = []
    for recording in rows:
        audio = file_url(recording.audio) or cdn_url(recording.audio_url)
        targets.append(_target(recording, "audio", audio))
        if recording.video_url:
            targets.append(_target(recording, "video", recording.video_url))
    return targets


def _target(recording: Recording, kind: Kind, url: str) -> Target:
    unit = recording.part.unit
    book = unit.book
    return Target(
        recording_id=recording.id,
        corpus=book.group.corpus_id,
        book=book.title or book.slug,
        unit=unit.slug,
        part=recording.part.slug,
        teacher=str(recording.teacher) if recording.teacher else "",
        kind=kind,
        url=url,
    )


def parts_json_targets(files: Iterable[Path], site_url: str) -> list[Target]:
    """The active links in web/data/mishna_parts.json and talmud_parts.json."""
    targets: list[Target] = []
    for path in files:
        data: dict[str, list[dict[str, str | bool]]] = json.loads(
            path.read_text(encoding="utf-8")
        )
        for group, entries in data.items():
            for entry in entries:
                if entry.get("active") is not True:
                    continue
                url = str(entry.get("url", ""))
                if url.startswith("/"):
                    url = site_url.rstrip("/") + url
                targets.append(
                    Target(
                        recording_id=None,
                        corpus=path.stem.removesuffix("_parts"),
                        book=str(entry.get("name", "")),
                        unit=group,
                        part="",
                        teacher="",
                        kind="page",
                        url=url,
                    )
                )
    return targets


def check_targets(
    targets: Sequence[Target],
    fetcher: Fetcher | None = None,
    *,
    timeout: float = 10.0,
    workers: int = 8,
) -> list[LinkCheck]:
    """Check every target, a few at a time; results keep the targets' order."""
    real = fetcher or Urllib3Fetcher()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        return list(pool.map(lambda t: check_link(t, real, timeout), targets))


@dataclass(frozen=True)
class Summary:
    checked: int
    ok: int
    broken: int
    missing: int


def summarize(results: Sequence[LinkCheck]) -> Summary:
    return Summary(
        checked=len(results),
        ok=sum(1 for r in results if r.ok),
        broken=sum(1 for r in results if r.outcome in ("broken", "unreachable")),
        missing=sum(1 for r in results if r.outcome == "missing"),
    )


COLUMNS = [
    "outcome",
    "status",
    "corpus",
    "book",
    "unit",
    "part",
    "teacher",
    "kind",
    "recording_id",
    "url",
    "error",
    "checked_at",
]


def _row(result: LinkCheck) -> list[str]:
    t = result.target
    return [
        result.outcome,
        "" if result.status is None else str(result.status),
        t.corpus,
        t.book,
        t.unit,
        t.part,
        t.teacher,
        t.kind,
        "" if t.recording_id is None else str(t.recording_id),
        t.url,
        result.error,
        result.checked_at.astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    ]


def as_csv(results: Sequence[LinkCheck]) -> str:
    """UTF-8 with a byte-order mark, so Excel shows Hebrew titles correctly."""
    out = io.StringIO()
    out.write("\ufeff")
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for result in results:
        writer.writerow(_row(result))
    return out.getvalue()


def as_table(results: Sequence[LinkCheck]) -> str:
    rows = [COLUMNS[:10], *(_row(r)[:10] for r in results)]
    widths = [min(max(len(row[i]) for row in rows), 60) for i in range(len(rows[0]))]
    lines = [
        "  ".join(cell[:60].ljust(widths[i]) for i, cell in enumerate(row)).rstrip()
        for row in rows
    ]
    return "\n".join(lines) + "\n"


def summary_line(summary: Summary) -> str:
    return (
        f"checked {summary.checked}, ok {summary.ok}, "
        f"broken {summary.broken}, missing {summary.missing}"
    )
