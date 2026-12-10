"""Spec 12: check_media_links, with a fake fetcher (no network in CI)."""

import io
import json
import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.media import api as media
from tssite.testing import CDN_STORAGE, make_recording


class FakeFetcher:
    """Answers by URL: an int status, a list of statuses (one per request) or
    "timeout"."""

    def __init__(self, answers: dict[str, int | list[int] | str]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def request(
        self, method: str, url: str, headers: dict[str, str], timeout: float
    ) -> media.Response:
        self.calls.append((method, url, headers))
        answer = self.answers[url]
        if answer == "timeout":
            raise TimeoutError("timed out")
        if isinstance(answer, list):
            return media.Response(answer.pop(0))
        assert isinstance(answer, int)
        return media.Response(answer)


def target(url: str) -> media.Target:
    return media.Target(None, "talmud", "Berakhot", "2", "", "", "audio", url)


class CheckLinkTests(SimpleTestCase):
    def test_outcomes(self) -> None:
        fetcher = FakeFetcher(
            {
                "https://a/ok.mp3": 200,
                "https://a/gone.mp3": 404,
                "https://a/nohead.mp3": [403, 206],
                "https://a/slow.mp3": "timeout",
            }
        )
        results = media.check_targets(
            [
                target("https://a/ok.mp3"),
                target("https://a/gone.mp3"),
                target("https://a/nohead.mp3"),
                target("https://a/slow.mp3"),
                target(""),
            ],
            fetcher,
            workers=2,
        )
        self.assertEqual(
            [r.outcome for r in results],
            ["ok", "broken", "ok", "unreachable", "missing"],
        )
        self.assertEqual(results[2].status, 206)
        self.assertIn(
            ("GET", "https://a/nohead.mp3", {"Range": "bytes=0-0"}), fetcher.calls
        )
        self.assertEqual(
            media.summarize(results),
            media.Summary(checked=5, ok=2, broken=2, missing=1),
        )

    def test_csv_has_a_bom_and_utc_times(self) -> None:
        result = media.check_link(
            media.Target(1, "mishna", "ברכות", "1", "", "", "audio", "https://a/x"),
            FakeFetcher({"https://a/x": 404}),
            5,
        )
        text = media.as_csv([result])
        self.assertTrue(text.startswith("\ufeffoutcome,status"))
        self.assertIn("ברכות", text)
        self.assertRegex(text, r",\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\r\n$")

    def test_parts_json_links_are_checked_against_the_site(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "talmud_parts.json"
            path.write_text(
                json.dumps(
                    {
                        "moed": [
                            {
                                "name": "Shabbat",
                                "url": "/talmud-study/s",
                                "active": True,
                            },
                            {
                                "name": "Eruvin",
                                "url": "/talmud-study/e",
                                "active": False,
                            },
                        ]
                    }
                )
            )
            targets = media.parts_json_targets([path], "https://example.org/")
        self.assertEqual(
            [t.url for t in targets], ["https://example.org/talmud-study/s"]
        )
        self.assertEqual(targets[0].corpus, "talmud")


@override_settings(**CDN_STORAGE)
class CommandTests(TestCase):
    def setUp(self) -> None:
        make_recording(division="talmud", section="berakhot", unit="2", audio="t/2.mp3")
        make_recording(division="talmud", section="berakhot", unit="3")  # no audio
        make_recording(division="mishna", section="berakhot", unit="1", audio="m/1.mp3")

    def run_command(self, fetcher: FakeFetcher, *args: str) -> tuple[str, str, int]:
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with mock.patch("tssite.media.links.Urllib3Fetcher", return_value=fetcher):
            try:
                call_command("check_media_links", *args, stdout=out, stderr=err)
            except SystemExit as exit_:
                code = int(str(exit_.code))
        return out.getvalue(), err.getvalue(), code

    def test_talmud_csv_lists_only_broken_rows_and_a_summary(self) -> None:
        fetcher = FakeFetcher({"https://cdn.example.com/t/2.mp3": 404})
        out, err, code = self.run_command(
            fetcher, "--corpus", "talmud", "--format", "csv"
        )
        self.assertEqual(code, 1)
        lines = out.lstrip("\ufeff").splitlines()
        self.assertEqual(len(lines), 3)  # header, the 404 and the missing one
        self.assertTrue(lines[1].startswith("broken,404,talmud"))
        self.assertTrue(lines[2].startswith("missing,,talmud"))
        self.assertIn("checked 2, ok 0, broken 1, missing 1", err)
        self.assertEqual(len(fetcher.calls), 1)  # the mishna one was not checked

    def test_all_good_exits_0(self) -> None:
        fetcher = FakeFetcher({"https://cdn.example.com/m/1.mp3": 200})
        out, err, code = self.run_command(fetcher, "--corpus", "mishna")
        self.assertEqual(code, 0)
        self.assertIn("checked 1, ok 1, broken 0, missing 0", err)
        self.assertEqual(out.count("\n"), 1)  # just the header

    def test_external_audio_urls_are_checked_too(self) -> None:
        recording = make_recording(division="parasha", section="bereshit", unit="1")
        recording.audio_url = "https://www.podcast.example/ep1.mp3"
        recording.save()
        fetcher = FakeFetcher({"https://www.podcast.example/ep1.mp3": 200})
        _, _, code = self.run_command(fetcher, "--corpus", "parasha")
        self.assertEqual((code, len(fetcher.calls)), (0, 1))
