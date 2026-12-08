"""Push notifications for the daily reminder (spec 70): the app (iOS and Android
through Firebase Cloud Messaging) and the browser (Web Push).

Sending goes through the `PushSender` protocol. `FakePushSender` (tests and dry
runs) only remembers what it was asked to send. The real senders exist but run
only when their keys are set and PUSH_ENABLED is on (decision D-19: the app
store and Firebase accounts are Jesse's; nothing here is set up or paid for):

* `FcmSender`: FCM HTTP v1 with a Google service account
  (`FCM_SERVICE_ACCOUNT_JSON`); FCM also delivers to iPhones once the APNs key is
  uploaded to the Firebase project.
* `WebPushSender`: a Web Push with *no payload*, signed with the VAPID key
  (`WEB_PUSH_VAPID_PRIVATE_KEY`); the service worker then asks
  /accounts/push/latest/ what to show, so nothing personal passes through the
  browser vendor's push service.

`DeviceGone` means the token is dead (uninstalled app, revoked permission): the
device is switched off.

Note: this uses `jwt` (PyJWT) and `cryptography`, which come with
django-allauth[socialaccount]; declare them in pyproject.toml if preferred.
"""

import base64
import json
import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

import jwt
import urllib3
from cryptography.hazmat.primitives import serialization
from django.conf import settings

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
WEB_PUSH_TTL_SECONDS = 12 * 60 * 60


@dataclass(frozen=True)
class PushMessage:
    title: str
    body: str
    # Where a tap opens (a path on the site)
    url: str


class DeviceGone(Exception):
    """The push service says this token or subscription no longer exists."""


class PushSender(Protocol):
    def send(self, platform: str, token: str, message: PushMessage) -> str:
        """Send one push; returns the provider's id (or "")."""
        ...


@dataclass
class FakePushSender:
    """Records what would be sent."""

    sent: list[tuple[str, str, PushMessage]] = field(default_factory=list)
    fail: bool = False
    gone: set[str] = field(default_factory=set)

    def send(self, platform: str, token: str, message: PushMessage) -> str:
        if token in self.gone:
            raise DeviceGone(token)
        if self.fail:
            raise RuntimeError("push is down")
        self.sent.append((platform, token, message))
        return f"fake-push-{len(self.sent)}"


def _http() -> urllib3.PoolManager:
    return urllib3.PoolManager(timeout=urllib3.Timeout(connect=5, read=15))


class FcmSender:
    """Firebase Cloud Messaging, HTTP v1 API."""

    def __init__(self, service_account_json: str) -> None:
        account = json.loads(service_account_json)
        if not isinstance(account, dict):
            raise ValueError("FCM_SERVICE_ACCOUNT_JSON is not a JSON object")
        self.project = str(account["project_id"])
        self.email = str(account["client_email"])
        self.key = str(account["private_key"])
        self.token_uri = str(
            account.get("token_uri", "https://oauth2.googleapis.com/token")
        )
        self.http = _http()
        self._token = ""
        self._expires = 0.0

    def _access_token(self) -> str:
        now = time.time()
        if self._token and now < self._expires - 60:
            return self._token
        assertion = jwt.encode(
            {
                "iss": self.email,
                "scope": FCM_SCOPE,
                "aud": self.token_uri,
                "iat": int(now),
                "exp": int(now) + 3600,
            },
            self.key,
            algorithm="RS256",
        )
        response = self.http.request(
            "POST",
            self.token_uri,
            fields={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
            encode_multipart=False,
        )
        if response.status != 200:
            raise RuntimeError(f"FCM token: HTTP {response.status}")
        data = json.loads(response.data)
        self._token = str(data["access_token"])
        self._expires = now + float(data.get("expires_in", 3600))
        return self._token

    def send(self, platform: str, token: str, message: PushMessage) -> str:
        body = {
            "message": {
                "token": token,
                "notification": {"title": message.title, "body": message.body},
                "data": {"url": message.url},
                "apns": {"payload": {"aps": {"sound": "default"}}},
            }
        }
        response = self.http.request(
            "POST",
            f"https://fcm.googleapis.com/v1/projects/{self.project}/messages:send",
            body=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self._access_token()}",
                "Content-Type": "application/json",
            },
        )
        if response.status == 404:
            raise DeviceGone(token)
        if response.status != 200:
            raise RuntimeError(f"FCM send: HTTP {response.status}")
        return str(json.loads(response.data).get("name", ""))


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def vapid_public_key(private_pem: str) -> str:
    """The applicationServerKey the browser needs (uncompressed P-256 point,
    base64url), from the VAPID private key."""
    key = serialization.load_pem_private_key(private_pem.encode(), password=None)
    point = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return _b64url(point)


class WebPushSender:
    """A payload-less Web Push to a browser subscription (RFC 8030 + VAPID, RFC 8292)."""

    def __init__(self, private_pem: str, subject: str) -> None:
        self.private_pem = private_pem
        self.public_key = vapid_public_key(private_pem)
        self.subject = subject
        self.http = _http()

    def send(self, platform: str, token: str, message: PushMessage) -> str:
        subscription = json.loads(token)
        if not isinstance(subscription, dict) or "endpoint" not in subscription:
            raise DeviceGone("not a push subscription")
        endpoint = str(subscription["endpoint"])
        parts = urlsplit(endpoint)
        if parts.scheme != "https":
            raise DeviceGone("push endpoint is not https")
        claims = {
            "aud": f"{parts.scheme}://{parts.netloc}",
            "exp": int(time.time()) + WEB_PUSH_TTL_SECONDS,
            "sub": self.subject,
        }
        signed = jwt.encode(claims, self.private_pem, algorithm="ES256")
        response = self.http.request(
            "POST",
            endpoint,
            body=b"",
            headers={
                "TTL": str(WEB_PUSH_TTL_SECONDS),
                "Urgency": "normal",
                "Authorization": f"vapid t={signed}, k={self.public_key}",
            },
        )
        if response.status in (404, 410):
            raise DeviceGone(endpoint)
        if response.status not in (200, 201, 202):
            raise RuntimeError(f"Web Push: HTTP {response.status}")
        return str(response.headers.get("Location", ""))


@dataclass
class RoutingSender:
    """Web subscriptions to Web Push, app tokens to FCM; a missing one refuses."""

    app: PushSender | None
    web: PushSender | None

    def send(self, platform: str, token: str, message: PushMessage) -> str:
        sender = self.web if platform == "web" else self.app
        if sender is None:
            raise RuntimeError(f"no push sender configured for {platform}")
        return sender.send(platform, token, message)


def default_push_sender() -> PushSender:
    app: PushSender | None = (
        FcmSender(settings.FCM_SERVICE_ACCOUNT_JSON)
        if settings.FCM_SERVICE_ACCOUNT_JSON
        else None
    )
    web: PushSender | None = (
        WebPushSender(settings.WEB_PUSH_VAPID_PRIVATE_KEY, settings.WEB_PUSH_SUBJECT)
        if settings.WEB_PUSH_VAPID_PRIVATE_KEY
        else None
    )
    return RoutingSender(app=app, web=web)
