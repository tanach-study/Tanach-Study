"""Spec 78: the car browse tree and the Alexa skill (verification and answers).
Certificates are made here; nothing reaches Amazon."""

import base64
import datetime
import json
from unittest import mock

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from django.test import TestCase, override_settings

from tssite.progress.api import LearnerSettings, RecordingPosition
from tssite.reminders.api import (
    NotFromAlexa,
    PlayItem,
    Today,
    cert_url_ok,
    respond,
    today_for,
    verify_request,
)
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
NOW = datetime.datetime(2026, 12, 8, 15, 0, tzinfo=datetime.UTC)
ON = override_settings(
    CAR_ENABLED=True,
    ALEXA_ENABLED=True,
    ALEXA_SKILL_ID="amzn1.ask.skill.ts",
    REMINDER_SITE_URL="https://www.example.com",
    **GOOGLE_ON,
    **CDN_STORAGE,
)


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_chain(
    host: str = "echo-api.amazon.com",
) -> tuple[list[x509.Certificate], rsa.RSAPrivateKey, bytes]:
    """A root, and a leaf for `host` signed by it: ([root], leaf key, leaf PEM)."""
    start = NOW - datetime.timedelta(days=30)
    end = NOW + datetime.timedelta(days=300)
    root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    root = (
        x509.CertificateBuilder()
        .subject_name(_name("Test Root"))
        .issuer_name(_name("Test Root"))
        .public_key(root_key.public_key())
        .serial_number(1)
        .not_valid_before(start)
        .not_valid_after(end)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()),
            critical=False,
        )
        .sign(root_key, hashes.SHA256())
    )
    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (
        x509.CertificateBuilder()
        .subject_name(_name(host))
        .issuer_name(root.subject)
        .public_key(leaf_key.public_key())
        .serial_number(2)
        .not_valid_before(start)
        .not_valid_after(end)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()),
            critical=False,
        )
        .sign(root_key, hashes.SHA256())
    )
    from cryptography.hazmat.primitives.serialization import Encoding

    return [root], leaf_key, leaf.public_bytes(Encoding.PEM)


def body(
    kind: str = "LaunchRequest", at: datetime.datetime = NOW, **request: object
) -> bytes:
    return json.dumps(
        {
            "version": "1.0",
            "context": {
                "System": {"application": {"applicationId": "amzn1.ask.skill.ts"}}
            },
            "request": {
                "type": kind,
                "timestamp": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                **request,
            },
        }
    ).encode()


def sign(key: rsa.RSAPrivateKey, data: bytes) -> str:
    return base64.b64encode(
        key.sign(data, padding.PKCS1v15(), hashes.SHA256())
    ).decode()


class VerifyTests(TestCase):
    def setUp(self) -> None:
        self.roots, self.key, self.pem = make_chain()

    def verify(
        self, data: bytes, signature: str, url: str, pem: bytes | None = None
    ) -> object:
        return verify_request(
            {"SignatureCertChainUrl": url, "Signature-256": signature},
            data,
            NOW,
            lambda _url: pem or self.pem,
            roots=self.roots,
        )

    def test_cert_urls(self) -> None:
        self.assertTrue(
            cert_url_ok("https://s3.amazonaws.com/echo.api/echo-api-cert.pem")
        )
        self.assertTrue(
            cert_url_ok("HTTPS://s3.amazonaws.com:443/echo.api/../echo.api/c.pem")
        )
        self.assertFalse(cert_url_ok("http://s3.amazonaws.com/echo.api/c.pem"))
        self.assertFalse(cert_url_ok("https://notamazon.com/echo.api/c.pem"))
        self.assertFalse(cert_url_ok("https://s3.amazonaws.com/EcHo.aPi/c.pem"))
        self.assertFalse(cert_url_ok("https://s3.amazonaws.com/invalid.path/c.pem"))
        self.assertFalse(cert_url_ok("https://s3.amazonaws.com:563/echo.api/c.pem"))

    def test_a_good_request(self) -> None:
        data = body()
        parsed = self.verify(
            data, sign(self.key, data), "https://s3.amazonaws.com/echo.api/1.pem"
        )
        self.assertIsInstance(parsed, dict)

    def test_bad_requests(self) -> None:
        data = body()
        with self.assertRaises(NotFromAlexa):
            self.verify(
                data + b" ",
                sign(self.key, data),
                "https://s3.amazonaws.com/echo.api/2.pem",
            )
        old = body(at=NOW - datetime.timedelta(minutes=5))
        with self.assertRaises(NotFromAlexa):
            self.verify(
                old, sign(self.key, old), "https://s3.amazonaws.com/echo.api/3.pem"
            )
        with self.assertRaises(NotFromAlexa):
            self.verify(data, sign(self.key, data), "https://evil.com/echo.api/4.pem")
        roots, key, pem = make_chain("evil.example.com")
        with self.assertRaises(NotFromAlexa):
            verify_request(
                {
                    "SignatureCertChainUrl": "https://s3.amazonaws.com/echo.api/5.pem",
                    "Signature-256": sign(key, data),
                },
                data,
                NOW,
                lambda _url: pem,
                roots=roots,
            )
        with self.assertRaises(NotFromAlexa):  # a chain to a root we don't trust
            verify_request(
                {
                    "SignatureCertChainUrl": "https://s3.amazonaws.com/echo.api/6.pem",
                    "Signature-256": sign(self.key, data),
                },
                data,
                NOW,
                lambda _url: self.pem,
                roots=make_chain()[0],
            )


ITEMS = [
    PlayItem(11, "Yehoshua 3", "R. A", "Yehoshua, perek 3", "https://cdn/3.mp3"),
    PlayItem(12, "Yehoshua 4", "R. A", "Yehoshua, perek 4", "https://cdn/4.mp3"),
]


def answer(
    kind: str = "LaunchRequest", today: Today | None = None, **extra: object
) -> dict[str, object]:
    data = json.loads(body(kind))
    data["request"].update(extra)
    result = respond(data, lambda: today or Today(ITEMS, False, ""))
    return result or {}


class RespondTests(TestCase):
    def test_launch_plays_today(self) -> None:
        response = json.dumps(answer())
        self.assertIn(
            "Today's perek: Yehoshua, perek 3. Then Yehoshua, perek 4.", response
        )
        self.assertIn('"playBehavior": "REPLACE_ALL"', response)
        self.assertIn("https://cdn/3.mp3", response)

    def test_rest_day_offers_a_review(self) -> None:
        response = json.dumps(answer(today=Today(ITEMS[:1], True, "Shabbat")))
        self.assertIn(
            "Today is Shabbat, so there's no new perek. Here's a review", response
        )
        quiet = json.dumps(answer(today=Today([], True, "Shabbat")))
        self.assertIn("Shabbat shalom", quiet)

    def test_controls(self) -> None:
        pause = answer("IntentRequest", intent={"name": "AMAZON.PauseIntent"})
        self.assertIn("AudioPlayer.Stop", json.dumps(pause))
        nearly = answer("AudioPlayer.PlaybackNearlyFinished", token="11")
        self.assertIn('"expectedPreviousToken": "11"', json.dumps(nearly))
        self.assertIn("https://cdn/4.mp3", json.dumps(nearly))
        self.assertEqual(answer("AudioPlayer.PlaybackNearlyFinished", token="12"), {})
        self.assertEqual(answer("AudioPlayer.PlaybackStarted"), {})
        self.assertIn(
            "You can say",
            json.dumps(answer("IntentRequest", intent={"name": "AMAZON.HelpIntent"})),
        )


@ON
class AlexaViewTests(TestCase):
    def post(self, data: bytes) -> int:
        return self.client.post(
            "/hooks/alexa/", data, content_type="application/json"
        ).status_code

    def test_unverified_is_refused(self) -> None:
        with self.assertLogs("web.views.voice", "WARNING"):
            self.assertEqual(self.post(body()), 400)

    def test_verified_and_the_skill_id(self) -> None:
        with (
            mock.patch(
                "web.views.voice.verify_request",
                side_effect=lambda _h, b, _n, _f: json.loads(b),
            ),
            mock.patch(
                "web.views.voice._public_today", return_value=Today(ITEMS, False, "")
            ),
        ):
            response = self.client.post(
                "/hooks/alexa/", body(), content_type="application/json"
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn("AudioPlayer.Play", response.content.decode())
            self.assertIn("no-store", response["Cache-Control"])
            with override_settings(ALEXA_SKILL_ID="amzn1.ask.skill.other"):
                self.assertEqual(self.post(body()), 400)

    @override_settings(ALEXA_ENABLED=False)
    def test_off_is_a_404(self) -> None:
        self.assertEqual(self.post(body()), 404)


@ON
class CarTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [
            make_recording(unit=str(n), audio=f"yehoshua/{n}.mp3") for n in range(1, 11)
        ]
        self.user = make_learner()
        LearnerSettings.objects.create(user=self.user, timezone="America/New_York")
        self.schedule = Schedule.objects.create(
            owner=self.user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )

    def test_today_and_review(self) -> None:
        tuesday = today_for(self.schedule, D(2026, 12, 8))
        self.assertEqual([i.title for i in tuesday.items], ["Yehoshua 3"])
        self.assertTrue(tuesday.items[0].url.startswith("https://"))
        shabbat = today_for(self.schedule, D(2026, 12, 12))
        self.assertTrue(shabbat.resting)
        self.assertEqual([i.title for i in shabbat.items], ["Yehoshua 6"])

    def test_browse_tree(self) -> None:
        RecordingPosition.objects.create(
            user=self.user,
            recording=self.recordings[1],
            position_seconds=872,
            duration_seconds=1800,
        )
        self.client.force_login(self.user)
        with mock.patch("web.views.voice.timezone.now", return_value=NOW):
            response = self.client.get("/accounts/car/browse/")
        self.assertIn("no-store", response["Cache-Control"])
        tree = response.json()
        self.assertEqual(tree["today"]["title"], "Today")
        self.assertEqual(tree["today"]["items"][0]["title"], "Yehoshua 3")
        self.assertEqual(tree["continue"]["items"][0]["offset_ms"], 872000)

    def test_signed_out_and_off(self) -> None:
        self.assertEqual(self.client.get("/accounts/car/browse/").status_code, 401)
        self.client.force_login(self.user)
        with override_settings(CAR_ENABLED=False):
            self.assertEqual(self.client.get("/accounts/car/browse/").status_code, 404)
