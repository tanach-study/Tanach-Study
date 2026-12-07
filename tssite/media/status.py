"""Which recordings can be played: the state the pages show, and the link check
that keeps `media_status` honest.

The pages ask `audio_state`: a recording with no audio address is "missing"
(shown as "Not yet recorded"), one whose file the last check found gone is
"restoring" (shown as "This recording is being restored"), everything else is
"ready". `check_media` (the management command) HEADs every audio address and
records what it found; the network is reached through a `Prober`, so tests use
a fake one and CI needs no network.

Only a 404 or 410 (or an empty file) marks a recording broken. A timeout, a 5xx or
a 403 says nothing about the file, so those leave the status as it was.
"""

import datetime
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal, Protocol
from urllib.parse import unquote, urlparse

import urllib3
from django.db.models import Q

from tssite.core.files import playable_url
from tssite.media.models import MediaStatus, Recording, TeamimReading
from tssite.media.schemas import KnownBroken

AudioState = Literal["ready", "missing", "restoring"]
Outcome = Literal["ok", "broken", "unreachable"]
Kind = Literal["recording", "teamim"]

USER_AGENT = "TanachStudy-check-media/1.0 (+https://tanachstudy.com)"
BATCH = 500


def audio_state(url: str, media_status: str) -> AudioState:
    """What a player should show for an audio address and its last check."""
    if not url:
        return "missing"
    if media_status == MediaStatus.BROKEN:
        return "restoring"
    return "ready"


# --- talking to the network -------------------------------------------------


@dataclass(frozen=True)
class Probe:
    """What one request found out about an address."""

    status: int
    content_length: int | None = None


class Prober(Protocol):
    def probe(
        self, method: str, url: str, headers: dict[str, str], timeout: float
    ) -> Probe:
        """Send one request; raise OSError (or a subclass) if it cannot."""
        ...


def _int_or_none(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _length(status: int, headers: Mapping[str, str]) -> int | None:
    """The file's size: Content-Length, or the total of a one-byte Content-Range."""
    content_range = headers.get("Content-Range")
    if status == 206 and content_range and "/" in content_range:
        return _int_or_none(content_range.rsplit("/", 1)[1])
    return _int_or_none(headers.get("Content-Length"))


class Urllib3Prober:
    """The real prober: up to 3 redirects, no retries, no body read."""

    def __init__(self) -> None:
        self._pool = urllib3.PoolManager(
            headers={"User-Agent": USER_AGENT}, retries=urllib3.Retry(0, redirect=3)
        )

    def probe(
        self, method: str, url: str, headers: dict[str, str], timeout: float
    ) -> Probe:
        try:
            response = self._pool.request(
                method, url, headers=headers, timeout=timeout, preload_content=False
            )
        except urllib3.exceptions.HTTPError as error:
            raise OSError(str(error)) from error
        response.release_conn()
        return Probe(response.status, _length(response.status, response.headers))


class RateLimiter:
    """At most `rate` requests per second across all threads."""

    def __init__(
        self,
        rate: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 1.0 / rate if rate > 0 else 0.0
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        if not self._interval:
            return
        with self._lock:
            now = self._clock()
            delay = self._next - now
            self._next = max(now, self._next) + self._interval
        if delay > 0:
            self._sleep(delay)


# --- what to check ----------------------------------------------------------


@dataclass(frozen=True)
class MediaTarget:
    kind: Kind
    pk: int
    url: str
    label: str


@dataclass(frozen=True)
class MediaCheck:
    target: MediaTarget
    outcome: Outcome
    http_status: int | None
    content_length: int | None
    error: str
    checked_at: datetime.datetime


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def collect_targets(
    corpus: str | None = None,
    limit: int | None = None,
    statuses: Sequence[str] | None = None,
) -> list[MediaTarget]:
    """Every recording's audio (and every teamim reading's) that has an address.

    `statuses` narrows to recordings last seen in one of those states.
    """
    recordings = Recording.objects.select_related(
        "part__unit__book__group__corpus", "teacher"
    ).order_by("part__unit__book__group__corpus__sequence", "id")
    readings = TeamimReading.objects.select_related(
        "recording__part__unit__book__group__corpus", "reader"
    ).order_by("id")
    if corpus:
        recordings = recordings.filter(part__unit__book__group__corpus__key=corpus)
        readings = readings.filter(
            recording__part__unit__book__group__corpus__key=corpus
        )
    if statuses:
        recordings = recordings.filter(media_status__in=statuses)
        readings = readings.filter(media_status__in=statuses)
    targets: list[MediaTarget] = []
    for recording in recordings:
        url = playable_url(recording.audio, recording.audio_url)
        if url:
            targets.append(MediaTarget("recording", recording.pk, url, str(recording)))
    for reading in readings:
        url = playable_url(reading.audio)
        if url:
            targets.append(MediaTarget("teamim", reading.pk, url, str(reading)))
    return targets[:limit] if limit else targets


def check_url(
    target: MediaTarget, prober: Prober, timeout: float, limiter: RateLimiter
) -> MediaCheck:
    """HEAD the address; a server that refuses HEAD (403, 405) gets a one-byte GET."""
    try:
        limiter.wait()
        found = prober.probe("HEAD", target.url, {}, timeout)
        if found.status in (403, 405):
            limiter.wait()
            found = prober.probe("GET", target.url, {"Range": "bytes=0-0"}, timeout)
    except OSError as error:
        return MediaCheck(
            target, "unreachable", None, None, str(error) or "error", _now()
        )
    outcome: Outcome
    note = ""
    if found.status in (404, 410):
        outcome, note = "broken", f"HTTP {found.status}"
    elif found.content_length == 0:
        outcome, note = "broken", "empty file"
    elif 200 <= found.status < 400:
        outcome = "ok"
    else:
        outcome, note = "unreachable", f"HTTP {found.status}"
    return MediaCheck(target, outcome, found.status, found.content_length, note, _now())


def check_media_targets(
    targets: Sequence[MediaTarget],
    prober: Prober | None = None,
    *,
    timeout: float = 10.0,
    rate: float = 5.0,
    workers: int = 4,
    limiter: RateLimiter | None = None,
) -> list[MediaCheck]:
    """Check every target, a few at a time but never faster than `rate` a second."""
    real = prober or Urllib3Prober()
    pace = limiter or RateLimiter(rate)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        return list(pool.map(lambda t: check_url(t, real, timeout, pace), targets))


# --- recording what was found ----------------------------------------------


@dataclass(frozen=True)
class Tally:
    checked: int
    ok: int
    broken: int
    unreachable: int
    restored: int  # was broken, loads now


def tally(checks: Sequence[MediaCheck], restored: int = 0) -> Tally:
    return Tally(
        checked=len(checks),
        ok=sum(1 for c in checks if c.outcome == "ok"),
        broken=sum(1 for c in checks if c.outcome == "broken"),
        unreachable=sum(1 for c in checks if c.outcome == "unreachable"),
        restored=restored,
    )


def apply_checks(checks: Iterable[MediaCheck]) -> int:
    """Write what the checks found; return how many broken ones load again.

    An unreachable address changes nothing (it says nothing about the file).
    Only the status fields are written, so an upload made meanwhile is safe.
    """
    found = [c for c in checks if c.outcome != "unreachable"]
    restored = 0
    for kind, model in (("recording", Recording), ("teamim", TeamimReading)):
        mine = {c.target.pk: c for c in found if c.target.kind == kind}
        pks = list(mine)
        for start in range(0, len(pks), BATCH):
            rows = model.objects.in_bulk(pks[start : start + BATCH])
            for pk, row in rows.items():
                check = mine[pk]
                if check.outcome == "ok":
                    if row.media_status == MediaStatus.BROKEN:
                        restored += 1
                    row.media_status = MediaStatus.OK
                    if isinstance(row, Recording):
                        row.audio_bytes = check.content_length
                else:
                    row.media_status = MediaStatus.BROKEN
                    if isinstance(row, Recording):
                        row.audio_bytes = None
                row.media_checked_at = check.checked_at
            fields = ["media_status", "media_checked_at"]
            if model is Recording:
                fields.append("audio_bytes")
            model.objects.bulk_update(rows.values(), fields)  # type: ignore[arg-type]  # in_bulk's values are `model` rows
    return restored


# --- the audit's list, for before the first crawl --------------------------


def url_key(url: str) -> str:
    """An address without its host, escapes or leading slash: how the audit's
    CDN URLs line up with the paths stored on a recording."""
    return unquote(urlparse(url).path).lstrip("/")


def mark_known_broken(entries: Iterable[KnownBroken]) -> tuple[int, int]:
    """Mark the recordings (and teamim readings) at these addresses broken.

    Only ones never checked are touched, so a real crawl always wins. Returns
    (rows marked, addresses that matched nothing).
    """
    wanted = {url_key(entry.url) for entry in entries}
    matched: set[str] = set()
    marked = 0
    unchecked = Q(media_status=MediaStatus.UNCHECKED)
    for recording in Recording.objects.filter(unchecked):
        key = url_key(playable_url(recording.audio, recording.audio_url))
        if key in wanted:
            matched.add(key)
            recording.media_status = MediaStatus.BROKEN
            recording.save(update_fields=["media_status"])
            marked += 1
    for reading in TeamimReading.objects.filter(unchecked):
        key = url_key(playable_url(reading.audio))
        if key in wanted:
            matched.add(key)
            reading.media_status = MediaStatus.BROKEN
            reading.save(update_fields=["media_status"])
            marked += 1
    return marked, len(wanted - matched)
