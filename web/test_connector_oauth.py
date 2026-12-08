"""The connector's personal tools over OAuth (spec 76)."""

import base64
import datetime
import hashlib
import json
from typing import TYPE_CHECKING
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from tssite.connector.api import (
    READ_PROGRESS,
    WRITE_PROGRESS,
    WRITE_REMINDERS,
    ToolError,
    personal_tools,
)
from tssite.progress.api import LearnerSettings, RecordingPosition
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

if TYPE_CHECKING:
    from django.test.client import _MonkeyPatchedWSGIResponse as Response

ON: dict[str, object] = {
    "CONNECTOR_ENABLED": True,
    "CONNECTOR_OAUTH_ENABLED": True,
    **GOOGLE_ON,
    **CDN_STORAGE,
}
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "a-long-random-verifier-string-for-pkce-0123456789abcdef"
CHALLENGE = (
    base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest())
    .rstrip(b"=")
    .decode()
)


def rpc(method: str, params: dict[str, object] | None = None) -> str:
    message: dict[str, object] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        message["params"] = params
    return json.dumps(message)


@override_settings(**ON)
class OAuthFlowTests(TestCase):
    def setUp(self) -> None:
        cache.clear()
        self.learner = make_learner()
        self.recording = make_recording(section="yehoshua", unit="1")

    def register(self, **extra: object) -> "Response":
        body: dict[str, object] = {
            "client_name": "Claude",
            "redirect_uris": [REDIRECT],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            **extra,
        }
        return self.client.post(
            "/o/register/", json.dumps(body), content_type="application/json"
        )

    def mcp(self, path: str, body: str, token: str = "") -> "Response":
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
        return self.client.post(path, body, content_type="application/json", **headers)  # type: ignore[arg-type]

    def connect(self, scope: str) -> dict[str, str]:
        """Register, consent as the learner, and trade the code for tokens."""
        registered = self.register()
        self.assertEqual(registered.status_code, 201, registered.content)
        client_id = str(registered.json()["client_id"])
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT,
            "scope": scope,
            "state": "xyz",
            "code_challenge": CHALLENGE,
            "code_challenge_method": "S256",
        }
        self.client.force_login(self.learner)
        page = self.client.get("/accounts/oauth/authorize/", params)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "<strong>Claude</strong>")
        self.assertContains(page, "See your schedule")
        self.assertIn("no-store", page["Cache-Control"])
        allowed = self.client.post(
            "/accounts/oauth/authorize/", {**params, "allow": "Authorize"}
        )
        self.assertEqual(allowed.status_code, 302)
        location = urlsplit(allowed["Location"])
        self.assertEqual(
            f"{location.scheme}://{location.netloc}{location.path}", REDIRECT
        )
        query = parse_qs(location.query)
        self.assertEqual(query["state"], ["xyz"])
        self.client.logout()
        token = self.client.post(
            "/o/token/",
            {
                "grant_type": "authorization_code",
                "code": query["code"][0],
                "redirect_uri": REDIRECT,
                "client_id": client_id,
                "code_verifier": VERIFIER,
            },
        )
        self.assertEqual(token.status_code, 200, token.content)
        data = token.json()
        return {
            "access": str(data["access_token"]),
            "refresh": str(data["refresh_token"]),
            "client_id": client_id,
        }

    def test_metadata_points_at_our_endpoints(self) -> None:
        server = self.client.get("/.well-known/oauth-authorization-server").json()
        self.assertEqual(
            server["authorization_endpoint"],
            "http://testserver/accounts/oauth/authorize/",
        )
        self.assertEqual(server["token_endpoint"], "http://testserver/o/token/")
        self.assertEqual(
            server["registration_endpoint"], "http://testserver/o/register/"
        )
        self.assertEqual(server["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(
            server["grant_types_supported"], ["authorization_code", "refresh_token"]
        )
        resource = self.client.get(
            "/.well-known/oauth-protected-resource/mcp/me"
        ).json()
        self.assertEqual(resource["resource"], "http://testserver/mcp/me")
        self.assertEqual(
            resource["authorization_servers"], ["https://www.tanachstudy.com"]
        )
        self.assertEqual(
            resource["scopes_supported"],
            sorted([READ_PROGRESS, WRITE_PROGRESS, WRITE_REMINDERS]),
        )

    def test_registration_is_narrowed(self) -> None:
        self.assertEqual(
            self.register(grant_types=["client_credentials"]).status_code, 400
        )
        self.assertEqual(
            self.register(redirect_uris=["http://evil.example/cb"]).status_code, 400
        )
        self.assertEqual(self.register(redirect_uris=[]).status_code, 400)
        self.assertEqual(self.register(response_types=["token"]).status_code, 400)
        bad = self.client.post("/o/register/", "nope", content_type="application/json")
        self.assertEqual(bad.json()["error"], "invalid_client_metadata")
        self.assertEqual(self.client.get("/o/register/").status_code, 405)
        with override_settings(CONNECTOR_REGISTER_PER_HOUR=1):
            cache.clear()
            self.assertEqual(self.register().status_code, 201)
            self.assertEqual(self.register().status_code, 429)

    def test_mcp_me_asks_for_sign_in(self) -> None:
        response = self.mcp("/mcp/me", rpc("initialize", {}))
        self.assertEqual(response.status_code, 401)
        self.assertIn(
            'resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp/me"',
            response["WWW-Authenticate"],
        )
        self.assertIn("no-store", response["Cache-Control"])
        bad = self.mcp("/mcp/me", rpc("ping"), token="not-a-token")
        self.assertEqual(bad.status_code, 401)
        self.assertIn('error="invalid_token"', bad["WWW-Authenticate"])
        # The public endpoint stays open without a token
        self.assertEqual(self.mcp("/mcp", rpc("ping")).status_code, 200)

    def test_the_whole_flow_scopes_and_disconnecting(self) -> None:
        tokens = self.connect(f"{READ_PROGRESS} {WRITE_PROGRESS}")
        listed = self.mcp("/mcp/me", rpc("tools/list"), tokens["access"]).json()
        names = [t["name"] for t in listed["result"]["tools"]]
        self.assertEqual(
            names[5:], ["my_today", "my_progress", "my_resume_point", "mark_done"]
        )
        self.assertNotIn("set_reminder", names)  # not granted
        marks = {
            t["name"]: t["annotations"]["readOnlyHint"]
            for t in listed["result"]["tools"]
        }
        self.assertFalse(marks["mark_done"])
        done = self.mcp(
            "/mcp/me",
            rpc(
                "tools/call",
                {"name": "mark_done", "arguments": {"recording_id": self.recording.pk}},
            ),
            tokens["access"],
        ).json()["result"]
        self.assertFalse(done["isError"], done)
        self.assertEqual(done["structuredContent"]["times"], 1)
        progress = self.mcp(
            "/mcp/me",
            rpc("tools/call", {"name": "my_progress", "arguments": {}}),
            tokens["access"],
        ).json()["result"]["structuredContent"]
        self.assertEqual(progress["perakim_learned"], 1)
        refused = self.mcp(
            "/mcp/me",
            rpc("tools/call", {"name": "set_reminder", "arguments": {"enabled": True}}),
            tokens["access"],
        ).json()
        self.assertEqual(refused["error"]["code"], -32602)
        # The same token works at /mcp too
        self.assertIn(
            "my_today",
            self.mcp("/mcp", rpc("tools/list"), tokens["access"]).content.decode(),
        )

        # Refresh: a new access token, the old refresh token is spent
        refreshed = self.client.post(
            "/o/token/",
            {
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh"],
                "client_id": tokens["client_id"],
            },
        )
        self.assertEqual(refreshed.status_code, 200, refreshed.content)
        access = str(refreshed.json()["access_token"])
        self.assertEqual(self.mcp("/mcp/me", rpc("ping"), access).status_code, 200)

        # Connected apps, then disconnect
        self.client.force_login(self.learner)
        page = self.client.get("/accounts/connections/")
        self.assertContains(page, "Claude")
        self.assertContains(page, "Mark a perek learned for you")
        app_id = page.context["connections"][0].application_id
        self.client.post("/accounts/connections/", {"application": app_id})
        self.assertNotContains(
            self.client.get("/accounts/connections/?removed=1"),
            "<strong>Claude</strong>",
        )
        self.assertEqual(self.mcp("/mcp/me", rpc("ping"), access).status_code, 401)

    def test_another_learner_sees_no_connection(self) -> None:
        self.connect(READ_PROGRESS)
        other = make_learner("yael")
        self.client.force_login(other)
        self.assertContains(
            self.client.get("/accounts/connections/"), "No apps are connected."
        )

    def test_a_deactivated_learner_token_stops_working(self) -> None:
        tokens = self.connect(READ_PROGRESS)
        User.objects.filter(pk=self.learner.pk).update(is_active=False)
        self.assertEqual(
            self.mcp("/mcp/me", rpc("ping"), tokens["access"]).status_code, 401
        )


class OffTests(TestCase):
    @override_settings(CONNECTOR_ENABLED=True, **GOOGLE_ON)
    def test_everything_is_404_and_tokens_are_ignored(self) -> None:
        for url in (
            "/.well-known/oauth-authorization-server",
            "/.well-known/oauth-protected-resource",
            "/accounts/oauth/authorize/",
            "/accounts/connections/",
        ):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        for url in ("/o/register/", "/o/token/", "/mcp/me"):
            self.assertEqual(
                self.client.post(
                    url, "{}", content_type="application/json"
                ).status_code,
                404,
                url,
            )
        response = self.client.post(
            "/mcp",
            rpc("tools/list"),
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer x",
        )
        self.assertEqual(len(response.json()["result"]["tools"]), 5)


@override_settings(**CDN_STORAGE)
class PersonalToolTests(TestCase):
    def setUp(self) -> None:
        self.learner = make_learner()
        self.tools = {
            t.name: t
            for t in personal_tools(
                self.learner,
                frozenset({READ_PROGRESS, WRITE_PROGRESS, WRITE_REMINDERS}),
            )
        }

    def run_tool(self, name: str, **arguments: object) -> dict[str, object]:
        tool = self.tools[name]
        result = tool.run(tool.input.model_validate(arguments))
        assert isinstance(result, dict)
        return result

    def test_resume_point_links_to_the_minute(self) -> None:
        self.assertFalse(self.run_tool("my_resume_point")["found"])
        recording = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        )
        RecordingPosition.objects.create(
            user=self.learner,
            recording=recording,
            position_seconds=754,
            duration_seconds=2400,
        )
        out = self.run_tool("my_resume_point")
        self.assertTrue(out["found"])
        self.assertEqual(out["at_seconds"], 754)
        item = out["class"]
        assert isinstance(item, dict)
        self.assertTrue(str(item["url"]).endswith(f"?t=754&r={recording.pk}"))

    def test_today_on_shabbat_is_a_rest_day_in_the_learners_zone(self) -> None:
        for n in range(1, 21):
            make_recording(unit=str(n), audio=f"y/{n}.mp3")
        Schedule.objects.create(
            owner=self.learner,
            name="My Nach",
            track="nach",
            start_date=datetime.date(2026, 12, 6),
            timezone="Asia/Jerusalem",
        )
        # Friday 23:00 UTC is already Shabbat in Jerusalem
        friday_night = datetime.datetime(2026, 12, 11, 23, 0, tzinfo=datetime.UTC)
        with mock.patch("django.utils.timezone.now", return_value=friday_night):
            out = self.run_tool("my_today")
        block = out["schedules"][0]  # type: ignore[index]
        self.assertEqual((block["state"], block["reason_he"]), ("rest", "שבת"))
        self.assertEqual(block["date"], "2026-12-12")
        sunday = datetime.datetime(2026, 12, 6, 9, 0, tzinfo=datetime.UTC)
        with mock.patch("django.utils.timezone.now", return_value=sunday):
            learn = self.run_tool("my_today")["schedules"][0]  # type: ignore[index]
        self.assertEqual(learn["state"], "learn")
        self.assertTrue(learn["items"])

    def test_set_reminder_needs_a_verified_email_and_a_daytime_hour(self) -> None:
        with self.assertRaises(ToolError):
            self.run_tool("set_reminder", enabled=True)
        EmailAddress.objects.create(
            user=self.learner, email=self.learner.email, verified=True, primary=True
        )
        with self.assertRaises(ToolError):
            self.run_tool("set_reminder", enabled=True, time="23:30")
        out = self.run_tool("set_reminder", enabled=True, time="06:30")
        self.assertEqual((out["enabled"], out["time"]), (True, "06:30"))
        learner = LearnerSettings.objects.get(user=self.learner)
        self.assertEqual(learner.reminder_time, datetime.time(6, 30))
        self.assertFalse(self.run_tool("set_reminder", enabled=False)["enabled"])

    def test_mark_done_unknown_recording(self) -> None:
        with self.assertRaises(ToolError):
            self.run_tool("mark_done", recording_id=999999)
