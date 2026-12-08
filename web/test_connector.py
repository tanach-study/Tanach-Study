"""The MCP connector (spec 53) and its how-to page (spec 54)."""

import io
import json

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings

from tssite.ask.api import Passage, replace_chunks
from tssite.connector.api import TOOLS
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording

ON: dict[str, object] = {"CONNECTOR_ENABLED": True, **CDN_STORAGE}


def teacher(lname: str, tradition: str = "") -> Teacher:
    return Teacher.objects.create(
        title="R.",
        fname="T",
        lname=lname,
        short_bio="",
        long_bio="",
        tradition=tradition,
    )


def every_item(value: object) -> list[dict[str, object]]:
    """Every dict in a result that has a recording or a ref (the 'items')."""
    found: list[dict[str, object]] = []
    if isinstance(value, dict):
        if "recording_id" in value or "ref" in value:
            found.append(value)
        for inner in value.values():
            found += every_item(inner)
    elif isinstance(value, list):
        for inner in value:
            found += every_item(inner)
    return found


@override_settings(**ON)
class McpTests(TestCase):
    def setUp(self) -> None:
        cache.clear()

    def rpc(
        self, method: str, params: dict[str, object] | None = None, **extra: object
    ) -> dict[str, object]:
        message: dict[str, object] = {"jsonrpc": "2.0", "id": 7, "method": method}
        if params is not None:
            message["params"] = params
        response = self.client.post(
            "/mcp", json.dumps(message), content_type="application/json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("no-store", response["Cache-Control"])
        data: dict[str, object] = response.json()
        return data

    def call(self, name: str, **arguments: object) -> dict[str, object]:
        data = self.rpc("tools/call", {"name": name, "arguments": arguments})
        result = data["result"]
        assert isinstance(result, dict)
        return result

    def structured(self, name: str, **arguments: object) -> dict[str, object]:
        result = self.call(name, **arguments)
        self.assertFalse(result["isError"], result)
        out = result["structuredContent"]
        assert isinstance(out, dict)
        # the text content says the same, for clients without structured output
        content = result["content"]
        assert isinstance(content, list)
        self.assertEqual(json.loads(content[0]["text"]), out)
        return out

    def test_initialize_and_list_tools(self) -> None:
        init = self.rpc(
            "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}}
        )
        result = init["result"]
        assert isinstance(result, dict)
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertEqual(result["serverInfo"]["name"], "tanach-study")
        tools = self.rpc("tools/list")["result"]["tools"]  # type: ignore[index]
        self.assertEqual(
            [t["name"] for t in tools],
            [
                "search_recordings",
                "get_perek",
                "todays_learning",
                "find_pasuk",
                "get_transcript_excerpt",
            ],
        )
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["annotations"]["readOnlyHint"])
        self.assertEqual(len(TOOLS), 5)

    def test_notification_gets_202(self) -> None:
        response = self.client.post(
            "/mcp",
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.content, b"")

    def test_errors(self) -> None:
        self.assertEqual(self.rpc("resources/list")["error"]["code"], -32601)  # type: ignore[index]
        bad = self.rpc(
            "tools/call", {"name": "get_perek", "arguments": {"sefer": "Yehoshua"}}
        )
        self.assertEqual(bad["error"]["code"], -32602)  # type: ignore[index]
        unknown = self.rpc("tools/call", {"name": "drop_tables", "arguments": {}})
        self.assertEqual(unknown["error"]["code"], -32602)  # type: ignore[index]
        parse = self.client.post("/mcp", "{not json", content_type="application/json")
        self.assertEqual(parse.json()["error"]["code"], -32700)
        self.assertTrue(self.call("get_perek", sefer="Hogwarts", perek=1)["isError"])

    def test_get_is_405_and_other_origins_403(self) -> None:
        self.assertEqual(self.client.get("/mcp").status_code, 405)
        response = self.client.post(
            "/mcp",
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
            content_type="application/json",
            HTTP_ORIGIN="https://evil.example",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.client.post(
                "/mcp/",
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
                content_type="application/json",
            ).status_code,
            200,
        )

    def test_rate_limit(self) -> None:
        with override_settings(CONNECTOR_RATE_LIMIT_PER_HOUR=1):
            self.rpc("ping")
            response = self.client.post(
                "/mcp",
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 429)

    def test_daf_on_nov_19_is_arachin_2_with_the_salem_recording(self) -> None:
        recording = make_recording(
            division="talmud",
            segment="kadashim",
            section="arachin",
            section_title="Arachin",
            unit="2",
            series="salem-archive",
            teacher=teacher("Salem"),
            audio="archives/Talmud/arachin-2.mp3",
        )
        out = self.structured("todays_learning", schedule="daf", date="2026-11-19")
        self.assertEqual(out["state"], "learn")
        self.assertIn("Arachin 2", str(out["note"]))
        item = out["items"][0]["recordings"][0]  # type: ignore[index]
        self.assertEqual(item["recording_id"], recording.pk)
        self.assertEqual(item["teacher"], "R. T Salem")
        self.assertEqual(item["title"], "Arachin 2")

    @override_settings(SHNAYIM_START_DATE="2026-12-06")
    def test_shabbat_is_a_rest_day_with_the_reason(self) -> None:
        for n in range(1, 21):
            make_recording(unit=str(n), audio=f"y/{n}.mp3")
        call_command("seed_featured_schedules", stdout=io.StringIO())
        weekday = self.structured(
            "todays_learning", schedule="shnayim", date="2026-12-07"
        )
        self.assertEqual(weekday["state"], "learn")
        self.assertEqual(
            weekday["url"], "https://www.tanachstudy.com/schedules/shnayim-leyom/"
        )
        review = self.structured(
            "todays_learning", schedule="parasha", date="2026-12-12"
        )
        self.assertEqual(review["state"], "review")  # the week's parts again
        out = self.structured("todays_learning", schedule="shnayim", date="2026-12-12")
        self.assertEqual(out["state"], "rest")
        self.assertEqual((out["reason"], out["reason_he"]), ("Shabbat", "שבת"))
        self.assertEqual(out["items"], [])

    def test_search_and_perek_list_sephardic_first_with_credit_and_links(self) -> None:
        make_recording(
            section="shofetim",
            section_title="Shofetim",
            unit="6",
            series="b",
            teacher=teacher("Cohen", "ashkenazic"),
        )
        first = make_recording(
            section="shofetim",
            section_title="Shofetim",
            unit="6",
            series="a",
            teacher=teacher("Mizrachi", "sephardic"),
        )
        replace_chunks(
            first.pk,
            [Passage(760_000, 800_000, "Gideon threshing wheat in the winepress")],
            source="t",
            published=True,
        )
        perek = self.structured("get_perek", sefer="Judges", perek=6)
        self.assertEqual(perek["title_he"], "שופטים ו׳")
        self.assertEqual(
            perek["url"], "https://www.tanachstudy.com/tanach-study/perakim/shofetim/6/"
        )
        self.assertEqual(perek["recordings"][0]["teacher"], "R. T Mizrachi")  # type: ignore[index]
        found = self.structured("search_recordings", query="Gideon winepress")
        self.assertEqual(found["results"][0]["recording_id"], first.pk)  # type: ignore[index]
        self.assertEqual(found["results"][0]["at_seconds"], 760)  # type: ignore[index]
        by_perek = self.structured("search_recordings", sefer="שופטים", perek=6)
        self.assertEqual(len(by_perek["results"]), 2)  # type: ignore[arg-type]
        excerpt = self.structured(
            "get_transcript_excerpt", recording_id=first.pk, around_ms=770_000
        )
        self.assertIn("winepress", str(excerpt["excerpt"]))
        pasuk = self.structured("find_pasuk", phrase="חזק ואמץ")
        self.assertTrue(pasuk["results"])
        for out in (perek, found, by_perek, excerpt, pasuk):
            items = every_item(out)
            self.assertTrue(items)
            for item in items:
                self.assertIn("credit", item)
                self.assertTrue(str(item["url"]).startswith("https://"), item)
                self.assertTrue(
                    str(item["url"]).startswith("https://www.tanachstudy.com/"), item
                )
                self.assertNotIn("\u200f", json.dumps(item, ensure_ascii=False))

    def test_connector_page(self) -> None:
        response = self.client.get("/connector/")
        self.assertContains(response, "https://www.tanachstudy.com/mcp")
        self.assertIn("s-maxage", response["Cache-Control"])


class OffTests(TestCase):
    def test_off_by_default(self) -> None:
        self.assertEqual(
            self.client.post("/mcp", "{}", content_type="application/json").status_code,
            404,
        )
        self.assertEqual(self.client.get("/connector/").status_code, 404)
