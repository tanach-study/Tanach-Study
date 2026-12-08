"""A captcha hook for public forms (O-5): Cloudflare Turnstile, off without a key.

`captcha_ok(token, address)` is True when no `TURNSTILE_SECRET_KEY` is set, so
forms work as before until Joey adds the keys. With a key, the token the
browser widget produced is checked with Cloudflare's siteverify endpoint (the
only outside call, made only then). Tests pass their own `CaptchaVerifier`.
"""

import json
import urllib.parse
import urllib.request
from typing import Protocol

from django.conf import settings

SITEVERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


class CaptchaVerifier(Protocol):
    def verify(self, token: str, address: str) -> bool: ...


class TurnstileVerifier:
    def __init__(self, secret: str, timeout: float = 5.0) -> None:
        self.secret = secret
        self.timeout = timeout

    def verify(self, token: str, address: str) -> bool:
        if not token:
            return False
        data = urllib.parse.urlencode(
            {"secret": self.secret, "response": token, "remoteip": address}
        ).encode()
        request = urllib.request.Request(SITEVERIFY, data=data, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                answer = json.loads(response.read())
        except (OSError, ValueError):
            return False
        return isinstance(answer, dict) and answer.get("success") is True


def captcha_enabled() -> bool:
    return bool(settings.TURNSTILE_SECRET_KEY and settings.TURNSTILE_SITE_KEY)


def captcha_ok(
    token: str, address: str, verifier: CaptchaVerifier | None = None
) -> bool:
    if verifier is not None:
        return verifier.verify(token, address)
    if not captcha_enabled():
        return True
    return TurnstileVerifier(settings.TURNSTILE_SECRET_KEY).verify(token, address)
