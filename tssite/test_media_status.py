"""Media status: what a player shows, the `check_media` link check, the audit's
known-broken list and the podcast enclosure sizes. No test reaches the network."""

import datetime
import http.server
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from io import StringIO
from unittest import mock

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.admin import RecordingAdmin
from tssite.media.api import (
    MediaCheck,
    MediaStatus,
    MediaTarget,
    Probe,
    RateLimiter,
    Recording,
    TeamimReading,
    apply_checks,
    audio_state,
    check_media_targets,
    collect_targets,
    known_broken,
    mark_known_broken,
)
from tssite.media.status import check_url, url_key
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording

CDN = "https://cdn.example.com"
NOW = datetime.datetime(2026, 12, 7, 12, tzinfo=datetime.UTC)


class FakeProber:
    """Answers from a table of url -> Probe (or an exception to raise)."""

    def __init__(self, answers: dict[str, Probe | OSError]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def probe(
        self, method: str, url: str, headers: dict[str, str], timeout: float
    ) -> Probe:
        self.calls.append((method, url, headers))
        answer = self.answers[url]
        if isinstance(answer, OSError):
            raise answer
        return answer


class ScriptedProber:
    """Answers each request with the next Probe in a list."""

    def __init__(self, answers: list[Probe]) -> None:
        self.answers = iter(answers)
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def probe(
        self, method: str, url: str, headers: dict[str, str], timeout: float
    ) -> Probe:
        self.calls.append((method, url, headers))
        return next(self.answers)


class NoWait(RateLimiter):
    def __init__(self) -> None:
        super().__init__(1000.0, sleep=lambda _: None)


def target(url: str = f"{CDN}/a.mp3", pk: int = 1) -> MediaTarget:
    return MediaTarget("recording", pk, url, "a recording")


class AudioStateTests(SimpleTestCase):
    def test_no_address_is_not_yet_recorded(self) -> None:
        self.assertEqual(audio_state("", "unchecked"), "missing")
        self.assertEqual(audio_state("", "broken"), "missing")

    def test_a_broken_file_is_being_restored(self) -> None:
        self.assertEqual(audio_state(f"{CDN}/a.mp3", "broken"), "restoring")

    def test_anything_else_plays(self) -> None:
        for status in ("unchecked", "ok"):
            self.assertEqual(audio_state(f"{CDN}/a.mp3", status), "ready")


class CheckUrlTests(SimpleTestCase):
    def check(self, answer: Probe | OSError) -> tuple[MediaCheck, FakeProber]:
        prober = FakeProber({f"{CDN}/a.mp3": answer})
        return check_url(target(), prober, 5.0, NoWait()), prober

    def test_ok_keeps_the_size(self) -> None:
        result, prober = self.check(Probe(200, 30034736))
        self.assertEqual(result.outcome, "ok")
        self.assertEqual(result.content_length, 30034736)
        self.assertEqual([c[0] for c in prober.calls], ["HEAD"])

    def test_404_and_410_are_broken(self) -> None:
        for status in (404, 410):
            result, _ = self.check(Probe(status))
            self.assertEqual((result.outcome, result.http_status), ("broken", status))

    def test_an_empty_file_is_broken(self) -> None:
        result, _ = self.check(Probe(200, 0))
        self.assertEqual((result.outcome, result.error), ("broken", "empty file"))

    def test_a_refused_head_is_retried_as_a_one_byte_get(self) -> None:
        prober = ScriptedProber([Probe(405), Probe(206, 4858543)])
        result = check_url(target(), prober, 5.0, NoWait())
        self.assertEqual((result.outcome, result.content_length), ("ok", 4858543))
        self.assertEqual(
            [(c[0], c[2]) for c in prober.calls],
            [("HEAD", {}), ("GET", {"Range": "bytes=0-0"})],
        )

    def test_a_timeout_or_a_server_error_says_nothing_about_the_file(self) -> None:
        for answer in (OSError("timed out"), Probe(503), Probe(403), Probe(429)):
            result, _ = self.check(answer)
            self.assertEqual(result.outcome, "unreachable")


class RateLimiterTests(SimpleTestCase):
    def test_requests_are_spaced_by_the_rate(self) -> None:
        now = [100.0]
        slept: list[float] = []

        def sleep(seconds: float) -> None:
            slept.append(round(seconds, 3))
            now[0] += seconds

        limiter = RateLimiter(4.0, clock=lambda: now[0], sleep=sleep)
        for _ in range(4):
            limiter.wait()
        self.assertEqual(slept, [0.25, 0.25, 0.25])

    def test_check_targets_asks_for_every_address_once(self) -> None:
        urls = [f"{CDN}/{n}.mp3" for n in range(6)]
        prober = FakeProber({url: Probe(200, 5) for url in urls})
        results = check_media_targets(
            [target(url, pk) for pk, url in enumerate(urls)],
            prober,
            rate=1000.0,
            workers=3,
        )
        self.assertEqual([r.target.url for r in results], urls)
        self.assertEqual(len(prober.calls), 6)


@override_settings(**CDN_STORAGE)
class ApplyChecksTests(TestCase):
    def result(
        self, kind: str, pk: int, outcome: str, length: int | None = None
    ) -> MediaCheck:
        return MediaCheck(
            MediaTarget(kind, pk, "u", "x"),  # type: ignore[arg-type]  # kind is "recording" or "teamim"
            outcome,  # type: ignore[arg-type]  # one of the outcomes
            404 if outcome == "broken" else 200,
            length,
            "",
            NOW,
        )

    def test_it_records_what_was_found(self) -> None:
        good = make_recording(unit="1", audio="a/1.mp3")
        gone = make_recording(unit="2", audio="a/2.mp3", audio_bytes=99)
        flaky = make_recording(unit="3", audio="a/3.mp3", media_status="ok")
        restored = make_recording(unit="4", audio="a/4.mp3", media_status="broken")
        reading = TeamimReading.objects.create(recording=good, audio="a/t.mp3")
        restored_count = apply_checks(
            [
                self.result("recording", good.pk, "ok", 1234),
                self.result("recording", gone.pk, "broken"),
                self.result("recording", flaky.pk, "unreachable"),
                self.result("recording", restored.pk, "ok", 77),
                self.result("teamim", reading.pk, "broken"),
            ]
        )
        self.assertEqual(restored_count, 1)
        for row in (good, gone, flaky, restored, reading):
            row.refresh_from_db()
        self.assertEqual((good.media_status, good.audio_bytes), ("ok", 1234))
        self.assertEqual((gone.media_status, gone.audio_bytes), ("broken", None))
        self.assertEqual(gone.media_checked_at, NOW)
        self.assertEqual(flaky.media_status, "ok")  # unchanged
        self.assertIsNone(flaky.media_checked_at)
        self.assertEqual((restored.media_status, restored.audio_bytes), ("ok", 77))
        self.assertEqual(reading.media_status, "broken")

    def test_collect_targets_runs_two_queries_however_many_recordings(self) -> None:
        for n in range(1, 8):
            recording = make_recording(unit=str(n), audio=f"a/{n}.mp3")
            TeamimReading.objects.create(recording=recording, audio=f"a/t{n}.mp3")
        with self.assertNumQueries(2):
            self.assertEqual(len(collect_targets()), 14)

    def test_collect_targets_skips_recordings_with_nothing_to_check(self) -> None:
        make_recording(unit="1")  # nothing recorded
        make_recording(unit="2", audio="a/2.mp3")
        make_recording(unit="3", audio_url="https://elsewhere.example/3.mp3")
        make_recording(division="talmud", section="shabbat", unit="5", audio="t/5.mp3")
        urls = [t.url for t in collect_targets()]
        self.assertEqual(
            sorted(urls),
            sorted(
                [
                    f"{CDN}/a/2.mp3",
                    "https://elsewhere.example/3.mp3",
                    f"{CDN}/t/5.mp3",
                ]
            ),
        )
        self.assertEqual(len(collect_targets("talmud")), 1)
        self.assertEqual(len(collect_targets(limit=1)), 1)
        make_recording(unit="6", audio="a/6.mp3", media_status="broken")
        self.assertEqual(
            [t.url for t in collect_targets(statuses=[MediaStatus.BROKEN])],
            [f"{CDN}/a/6.mp3"],
        )


@override_settings(**CDN_STORAGE)
class CheckMediaCommandTests(TestCase):
    def run_command(
        self, answers: dict[str, Probe | OSError], *args: str
    ) -> tuple[int, str, str]:
        prober = FakeProber(answers)
        out, err = StringIO(), StringIO()
        code = 0
        with mock.patch("tssite.media.status.Urllib3Prober", return_value=prober):
            try:
                call_command(
                    "check_media", "--rate", "1000", *args, stdout=out, stderr=err
                )
            except SystemExit as exit_:
                code = int(exit_.code or 0)
        return code, out.getvalue(), err.getvalue()

    def setUp(self) -> None:
        self.good = make_recording(unit="1", audio="a/1.mp3")
        self.gone = make_recording(unit="2", audio="a/2.mp3")
        self.answers: dict[str, Probe | OSError] = {
            f"{CDN}/a/1.mp3": Probe(200, 5000),
            f"{CDN}/a/2.mp3": Probe(404),
        }

    def test_it_marks_404s_stores_sizes_and_exits_1(self) -> None:
        code, out, err = self.run_command(self.answers)
        self.assertEqual(code, 1)
        self.assertIn("a/2.mp3", out)
        self.assertNotIn("a/1.mp3", out)
        self.assertIn("checked 2, ok 1, broken 1, unreachable 0, restored 0", err)
        self.good.refresh_from_db()
        self.gone.refresh_from_db()
        self.assertEqual((self.good.media_status, self.good.audio_bytes), ("ok", 5000))
        self.assertEqual(self.gone.media_status, "broken")

    def test_dry_run_writes_nothing(self) -> None:
        code, _, err = self.run_command(self.answers, "--dry-run")
        self.assertEqual(code, 1)
        self.assertIn("dry run", err)
        self.gone.refresh_from_db()
        self.assertEqual(self.gone.media_status, "unchecked")

    def test_a_clean_run_exits_0_and_a_restored_file_plays_again(self) -> None:
        Recording.objects.filter(pk=self.gone.pk).update(media_status="broken")
        self.answers[f"{CDN}/a/2.mp3"] = Probe(200, 321)
        code, _, err = self.run_command(self.answers, "--recheck-broken")
        self.assertEqual(code, 0)
        self.assertIn("checked 1, ok 1, broken 0, unreachable 0, restored 1", err)
        self.gone.refresh_from_db()
        self.assertEqual((self.gone.media_status, self.gone.audio_bytes), ("ok", 321))

    def test_csv_output_and_unreachable_addresses(self) -> None:
        self.answers[f"{CDN}/a/1.mp3"] = OSError("timed out")
        code, out, _ = self.run_command(self.answers, "--format", "csv")
        self.assertEqual(code, 1)
        lines = out.strip().splitlines()
        self.assertEqual(lines[0], "outcome,http_status,kind,id,what,url,error")
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].startswith("unreachable,,recording,"))
        self.good.refresh_from_db()
        self.assertEqual(self.good.media_status, "unchecked")


@override_settings(**CDN_STORAGE)
class KnownBrokenTests(TestCase):
    def test_the_audits_list_is_the_162_addresses_that_404(self) -> None:
        entries = known_broken()
        self.assertEqual(len(entries), 162)
        self.assertEqual(len({e.url for e in entries}), 162)
        self.assertTrue(
            all(e.url.startswith("https://cdn.tanachstudy.com/") for e in entries)
        )

    def test_url_key_ignores_host_escapes_and_slashes(self) -> None:
        self.assertEqual(
            url_key("https://cdn.tanachstudy.com/archives/a%20b.mp3"),
            url_key("/archives/a b.mp3"),
        )

    def test_it_marks_matching_recordings_once_and_never_overrides_a_crawl(
        self,
    ) -> None:
        first = known_broken()[0]
        path = url_key(first.url)
        listed = make_recording(unit="1", audio=path)
        twin = make_recording(unit="2", audio=f"/{path}")  # two records, one file
        crawled = make_recording(unit="3", audio=path, media_status="ok")
        unrelated = make_recording(unit="4", audio="archives/other.mp3")
        marked, unmatched = mark_known_broken([first])
        self.assertEqual((marked, unmatched), (2, 0))
        for row in (listed, twin, crawled, unrelated):
            row.refresh_from_db()
        self.assertEqual(
            [r.media_status for r in (listed, twin, crawled, unrelated)],
            ["broken", "broken", "ok", "unchecked"],
        )
        self.assertEqual(mark_known_broken([first]), (0, 1))  # safe to run again

    def test_the_command_reports_what_it_did(self) -> None:
        out = StringIO()
        call_command("seed_known_broken", stdout=out)
        self.assertIn("162 known-broken addresses: marked 0", out.getvalue())

    def test_teamim_readings_match_too(self) -> None:
        eichah = next(e for e in known_broken() if e.kind == "teamim")
        reading = TeamimReading.objects.create(
            recording=make_recording(unit="1", audio="x/1.mp3"),
            reader=Teacher.objects.create(title="Mr.", fname="Max", lname="Tawil"),
            audio=url_key(eichah.url),
        )
        marked, _ = mark_known_broken([eichah])
        reading.refresh_from_db()
        self.assertEqual((marked, reading.media_status), (1, "broken"))


class MigrationSafetyTests(TestCase):
    def test_the_previous_releases_insert_still_works(self) -> None:
        """Old code does not know the new columns; the database fills them in."""
        recording = make_recording(unit="1")
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_recording (part_id, series_id) VALUES (%s, %s)",
                [recording.part_id, recording.series_id],
            )
        statuses = set(Recording.objects.values_list("media_status", flat=True))
        self.assertEqual(statuses, {"unchecked"})


class AdminMediaTests(TestCase):
    def setUp(self) -> None:
        user = get_user_model().objects.create_superuser("root", "r@example.com", "pw")
        self.client.force_login(user)
        self.fine = make_recording(unit="1", audio="a/1.mp3", media_status="ok")
        self.gone = make_recording(unit="2", audio="a/2.mp3", media_status="broken")

    def test_staff_can_filter_by_status_and_hide_or_restore_players(self) -> None:
        response = self.client.get(
            "/admin/tssite/recording/?media_status__exact=broken"
        )
        self.assertContains(response, f"/recording/{self.gone.pk}/change/")
        self.assertNotContains(response, f"/recording/{self.fine.pk}/change/")
        url = "/admin/tssite/recording/"
        self.client.post(
            url, {"action": "mark_media_broken", "_selected_action": [self.fine.pk]}
        )
        self.client.post(
            url, {"action": "mark_media_ok", "_selected_action": [self.gone.pk]}
        )
        self.fine.refresh_from_db()
        self.gone.refresh_from_db()
        self.assertEqual(
            (self.fine.media_status, self.gone.media_status), ("broken", "ok")
        )

    def test_a_new_upload_resets_the_status_until_the_next_check(self) -> None:
        model_admin = RecordingAdmin(Recording, admin.site)
        self.gone.audio_bytes = 5
        form = mock.Mock(changed_data=["audio"])
        with mock.patch("tssite.admin.create_transcoder_job"):
            model_admin.save_model(mock.Mock(), self.gone, form, True)
        self.gone.refresh_from_db()
        self.assertEqual(
            (self.gone.media_status, self.gone.audio_bytes, self.gone.media_checked_at),
            ("unchecked", None, None),
        )


class QuietHandler(http.server.BaseHTTPRequestHandler):
    """A tiny CDN: /ok.mp3 is 11 bytes, /nohead.mp3 refuses HEAD, the rest 404."""

    def do_HEAD(self) -> None:
        if self.path == "/ok.mp3":
            self.send_response(200)
            self.send_header("Content-Length", "11")
        elif self.path == "/nohead.mp3":
            self.send_response(405)
        else:
            self.send_response(404)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/nohead.mp3" and self.headers.get("Range") == "bytes=0-0":
            self.send_response(206)
            self.send_header("Content-Range", "bytes 0-0/2048")
            self.send_header("Content-Length", "1")
            self.end_headers()
            self.wfile.write(b"x")
        else:
            self.do_HEAD()

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def local_cdn() -> Iterator[str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


class RealHttpTests(TestCase):
    def test_the_real_prober_reads_status_and_size_from_a_local_server(self) -> None:
        with local_cdn() as base:
            ok = make_recording(unit="1", audio_url=f"{base}/ok.mp3")
            nohead = make_recording(unit="2", audio_url=f"{base}/nohead.mp3")
            gone = make_recording(unit="3", audio_url=f"{base}/gone.mp3")
            out, err = StringIO(), StringIO()
            with self.assertRaises(SystemExit) as raised:
                call_command("check_media", "--rate", "1000", stdout=out, stderr=err)
        self.assertEqual(raised.exception.code, 1)
        for row in (ok, nohead, gone):
            row.refresh_from_db()
        self.assertEqual((ok.media_status, ok.audio_bytes), ("ok", 11))
        self.assertEqual((nohead.media_status, nohead.audio_bytes), ("ok", 2048))
        self.assertEqual(gone.media_status, "broken")

    def test_a_dead_port_is_unreachable_not_broken(self) -> None:
        with local_cdn() as base:
            pass  # shut down again: nothing listens on that port now
        row = make_recording(unit="1", audio_url=f"{base}/ok.mp3")
        err = StringIO()
        call_command(
            "check_media",
            "--rate",
            "1000",
            "--timeout",
            "1",
            stdout=StringIO(),
            stderr=err,
        )  # no SystemExit: nothing is known to be broken
        row.refresh_from_db()
        self.assertEqual(row.media_status, "unchecked")
        self.assertIn("unreachable 1", err.getvalue())
