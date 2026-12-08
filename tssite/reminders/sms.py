"""SMS for the daily text (spec 75): sending and checking the inbound webhook.

Sending goes through the `SmsSender` protocol: `TwilioSmsSender` talks to Twilio's
REST API, `FakeSmsSender` (tests and dry runs) only remembers. Nothing here runs
unless SMS_ENABLED=1 and the provider keys are set: the provider and the
per-message budget are Jesse's decision (D-37), and US sending needs 10DLC (or
toll-free) registration first (O-10, Joey). Amazon End User Messaging would fit
the same protocol if preferred.
"""

import base64
import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

import urllib3
from django.conf import settings


class SmsSender(Protocol):
    def send_text(self, to: str, text: str) -> str:
        """Send one SMS; returns the provider's message id."""
        ...


@dataclass
class FakeSmsSender:
    texts: list[tuple[str, str]] = field(default_factory=list)
    fail: bool = False

    def send_text(self, to: str, text: str) -> str:
        if self.fail:
            raise RuntimeError("SMS is down")
        self.texts.append((to, text))
        return f"fake-sms-{len(self.texts)}"


class TwilioSmsSender:
    def __init__(self, account_sid: str, auth_token: str, from_number: str) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number
        self.http = urllib3.PoolManager(timeout=urllib3.Timeout(connect=5, read=15))

    def send_text(self, to: str, text: str) -> str:
        credentials = base64.b64encode(
            f"{self.account_sid}:{self.auth_token}".encode()
        ).decode()
        response = self.http.request(
            "POST",
            f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json",
            fields={"To": to, "From": self.from_number, "Body": text},
            encode_multipart=False,
            headers={"Authorization": f"Basic {credentials}"},
        )
        if response.status not in (200, 201):
            raise RuntimeError(f"Twilio: HTTP {response.status}")
        data = response.json()
        return str(data.get("sid", "")) if isinstance(data, dict) else ""


def default_sms_sender() -> SmsSender:
    if not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN):
        raise RuntimeError(
            "SMS keys are not set (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)"
        )
    return TwilioSmsSender(
        settings.TWILIO_ACCOUNT_SID,
        settings.TWILIO_AUTH_TOKEN,
        settings.SMS_FROM_NUMBER,
    )


def twilio_signature(url: str, params: Mapping[str, str], token: str) -> str:
    """Twilio's X-Twilio-Signature: HMAC-SHA1 over the full URL followed by each
    POST parameter's name and value, sorted by name, base64."""
    data = url + "".join(f"{key}{params[key]}" for key in sorted(params))
    digest = hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def twilio_signature_ok(url: str, params: Mapping[str, str], signature: str) -> bool:
    token = settings.TWILIO_AUTH_TOKEN
    if not token or not signature:
        return False
    return hmac.compare_digest(twilio_signature(url, params, token), signature)
