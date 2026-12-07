"""WhatsApp Business Platform (Cloud API): sending, and reading the webhook.

Sending goes through the `WhatsAppSender` protocol: `CloudApiSender` talks to
Meta, `FakeSender` (tests and dry runs) just remembers what it was asked to
send. Nothing here runs unless `WHATSAPP_ENABLED=1` (decision D-6), and CI never
reaches the network.

A business-started message must be a pre-approved *template*; a free-form text
reply is allowed only inside the 24 hours after the learner wrote to us.
"""

import hashlib
import hmac
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import urllib3
from django.conf import settings

GRAPH = "https://graph.facebook.com/v20.0"
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize_number(text: str) -> str | None:
    """A phone number as E.164 ("+14155550123"), or None if it is not one.

    A number from the webhook has no plus ("14155550123"); one typed by a
    learner may have spaces, dashes or brackets."""
    cleaned = re.sub(r"[\s\-().]", "", text.strip())
    if cleaned and not cleaned.startswith("+"):
        cleaned = "+" + cleaned
    return cleaned if _E164.match(cleaned) else None


def hash_number(number: str) -> str:
    """A salted hash of a number, all we keep of a sender we do not know."""
    key = f"whatsapp-number:{settings.SECRET_KEY}".encode()
    return hmac.new(key, number.encode(), hashlib.sha256).hexdigest()


class WhatsAppSender(Protocol):
    def send_template(
        self, to: str, template: str, params: Sequence[str], language: str = "en"
    ) -> str:
        """Send an approved template; returns the provider's message id."""
        ...

    def send_text(self, to: str, text: str) -> str:
        """A free-form reply (only inside the 24-hour window); the message id."""
        ...


@dataclass
class FakeSender:
    """Records what would be sent."""

    templates: list[tuple[str, str, tuple[str, ...]]] = field(default_factory=list)
    texts: list[tuple[str, str]] = field(default_factory=list)
    fail: bool = False

    def send_template(
        self, to: str, template: str, params: Sequence[str], language: str = "en"
    ) -> str:
        if self.fail:
            raise RuntimeError("WhatsApp is down")
        self.templates.append((to, template, tuple(params)))
        return f"fake-t-{len(self.templates)}"

    def send_text(self, to: str, text: str) -> str:
        if self.fail:
            raise RuntimeError("WhatsApp is down")
        self.texts.append((to, text))
        return f"fake-x-{len(self.texts)}"


@dataclass
class CloudApiSender:
    """The real thing (not used in tests)."""

    phone_number_id: str
    access_token: str

    def _post(self, payload: dict[str, object]) -> str:
        response = urllib3.PoolManager().request(
            "POST",
            f"{GRAPH}/{self.phone_number_id}/messages",
            body=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
            },
            timeout=20.0,
        )
        if response.status >= 300:
            raise RuntimeError(f"WhatsApp answered {response.status}")
        data = json.loads(response.data)
        messages = data.get("messages") if isinstance(data, dict) else None
        if isinstance(messages, list) and messages and isinstance(messages[0], dict):
            return str(messages[0].get("id", ""))
        return ""

    def send_template(
        self, to: str, template: str, params: Sequence[str], language: str = "en"
    ) -> str:
        return self._post(
            {
                "messaging_product": "whatsapp",
                "to": to.lstrip("+"),
                "type": "template",
                "template": {
                    "name": template,
                    "language": {"code": language},
                    "components": [
                        {
                            "type": "body",
                            "parameters": [{"type": "text", "text": p} for p in params],
                        }
                    ],
                },
            }
        )

    def send_text(self, to: str, text: str) -> str:
        return self._post(
            {
                "messaging_product": "whatsapp",
                "to": to.lstrip("+"),
                "type": "text",
                "text": {"body": text},
            }
        )


def default_whatsapp_sender() -> WhatsAppSender:
    if not (settings.WHATSAPP_PHONE_NUMBER_ID and settings.WHATSAPP_ACCESS_TOKEN):
        raise RuntimeError(
            "WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_ACCESS_TOKEN are not set"
        )
    return CloudApiSender(
        settings.WHATSAPP_PHONE_NUMBER_ID, settings.WHATSAPP_ACCESS_TOKEN
    )


def signature_ok(body: bytes, header: str) -> bool:
    """Whether `X-Hub-Signature-256` is the HMAC of the body under the app secret."""
    secret = settings.WHATSAPP_APP_SECRET
    if not secret or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


@dataclass(frozen=True)
class Incoming:
    number: str  # E.164
    body: str
    provider_id: str


@dataclass(frozen=True)
class StatusUpdate:
    provider_id: str
    status: str  # sent | delivered | read | failed


def _dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def parse_webhook(payload: object) -> tuple[list[Incoming], list[StatusUpdate]]:
    """The text messages and the delivery statuses in a Cloud API webhook body
    (anything else, such as images or reactions, is ignored)."""
    incoming: list[Incoming] = []
    statuses: list[StatusUpdate] = []
    for entry in _list(_dict(payload).get("entry")):
        for change in _list(_dict(entry).get("changes")):
            value = _dict(_dict(change).get("value"))
            for raw in _list(value.get("messages")):
                message = _dict(raw)
                number = normalize_number(str(message.get("from", "")))
                body = ""
                if message.get("type") == "text":
                    body = str(_dict(message.get("text")).get("body", ""))
                elif message.get("type") == "reaction":
                    body = str(_dict(message.get("reaction")).get("emoji", ""))
                if number and body:
                    incoming.append(Incoming(number, body, str(message.get("id", ""))))
            for raw in _list(value.get("statuses")):
                status = _dict(raw)
                if status.get("id") and status.get("status"):
                    statuses.append(
                        StatusUpdate(str(status["id"]), str(status["status"]))
                    )
    return incoming, statuses
