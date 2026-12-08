"""An Alexa skill for 'play today's perek' (spec 78), hosted in Django at
POST /hooks/alexa/.

`verify_request` does what Amazon requires of a skill hosted outside Lambda:
the certificate URL is Amazon's (https, s3.amazonaws.com, /echo.api/), the
certificate chain is valid today and for echo-api.amazon.com, the body's
Signature-256 verifies with it, and the timestamp is within 150 seconds.
`respond` turns a request into the skill's answer: AudioPlayer.Play of today's
perek, a review on Shabbat and yom tov, and the usual Pause, Resume, Help and
Stop. Unlinked speakers play the public שניים ליום; account linking (spec 76's
OAuth) is not built yet.

Off until ALEXA_ENABLED (decision D-19, with the app).
"""

import base64
import datetime
import json
import posixpath
from collections.abc import Callable
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

from tssite.reminders.voice import PlayItem, Today, item_by_id

MAX_SKEW = datetime.timedelta(seconds=150)
ALEXA_HOST = "echo-api.amazon.com"

type Json = dict[str, object]
type FetchCert = Callable[[str], bytes]


class NotFromAlexa(Exception):
    pass


def cert_url_ok(url: str) -> bool:
    parts = urlsplit(url)
    path = posixpath.normpath(parts.path) if parts.path else ""
    return (
        parts.scheme.lower() == "https"
        and (parts.hostname or "").lower() == "s3.amazonaws.com"
        and path.startswith("/echo.api/")
        and parts.port in (None, 443)
    )


_CERTS: dict[str, list[x509.Certificate]] = {}


def _chain(url: str, fetch: FetchCert) -> list[x509.Certificate]:
    if url not in _CERTS:
        _CERTS[url] = x509.load_pem_x509_certificates(fetch(url))
    return _CERTS[url]


def default_roots() -> list[x509.Certificate]:
    import certifi  # Mozilla's roots (a dependency of botocore and urllib3 users)

    with open(certifi.where(), "rb") as pem:
        return x509.load_pem_x509_certificates(pem.read())


def verify_request(
    headers: dict[str, str],
    body: bytes,
    now: datetime.datetime,
    fetch: FetchCert,
    roots: list[x509.Certificate] | None = None,
) -> Json:
    """The parsed request, or NotFromAlexa."""
    url = headers.get("SignatureCertChainUrl", "")
    signature = headers.get("Signature-256", "")
    if not cert_url_ok(url) or not signature:
        raise NotFromAlexa("bad certificate URL or no signature")
    chain = _chain(url, fetch)
    if not chain:
        raise NotFromAlexa("no certificate")
    leaf, intermediates = chain[0], chain[1:]
    try:
        verifier = (
            PolicyBuilder()
            .store(Store(roots if roots is not None else default_roots()))
            .time(now)
            .build_server_verifier(x509.DNSName(ALEXA_HOST))
        )
        verifier.verify(leaf, intermediates)
    except (VerificationError, ValueError) as error:
        raise NotFromAlexa(f"certificate: {error}") from error
    key = leaf.public_key()
    if not isinstance(key, rsa.RSAPublicKey):
        raise NotFromAlexa("not an RSA certificate")
    try:
        key.verify(
            base64.b64decode(signature), body, padding.PKCS1v15(), hashes.SHA256()
        )
    except (InvalidSignature, ValueError) as error:
        raise NotFromAlexa("bad signature") from error
    try:
        loaded: object = json.loads(body)
    except ValueError as error:
        raise NotFromAlexa("bad body") from error
    data = _dict(loaded)
    try:
        stamp = datetime.datetime.fromisoformat(
            str(_dict(data.get("request")).get("timestamp", "")).replace("Z", "+00:00")
        )
    except ValueError as error:
        raise NotFromAlexa("bad body") from error
    if stamp.tzinfo is None or abs(now - stamp) > MAX_SKEW:
        raise NotFromAlexa("too old")
    return data


def _dict(value: object) -> Json:
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else {}


def application_id(data: Json) -> str:
    system = _dict(_dict(data.get("context")).get("System"))
    return str(_dict(system.get("application")).get("applicationId", ""))


def _speech(text: str, end: bool = True) -> Json:
    return {
        "version": "1.0",
        "response": {
            "outputSpeech": {"type": "PlainText", "text": text},
            "shouldEndSession": end,
        },
    }


def _directive(item: PlayItem, offset_ms: int = 0, after: str = "") -> Json:
    stream: Json = {
        "url": item.url,
        "token": str(item.recording_id),
        "offsetInMilliseconds": offset_ms,
    }
    if after:
        stream["expectedPreviousToken"] = after
    return {
        "type": "AudioPlayer.Play",
        "playBehavior": "ENQUEUE" if after else "REPLACE_ALL",
        "audioItem": {
            "stream": stream,
            "metadata": {"title": item.title, "subtitle": item.subtitle},
        },
    }


def _play(item: PlayItem, intro: str, offset_ms: int = 0) -> Json:
    response: Json = {
        "directives": [_directive(item, offset_ms)],
        "shouldEndSession": True,
    }
    if intro:
        response["outputSpeech"] = {"type": "PlainText", "text": intro}
    return {"version": "1.0", "response": response}


def _stop() -> Json:
    return {
        "version": "1.0",
        "response": {
            "directives": [{"type": "AudioPlayer.Stop"}],
            "shouldEndSession": True,
        },
    }


HELP = (
    "You can say: play today's perek, or pause, or resume. Tanach Study plays "
    "today's perek of the Shnayim LeYom schedule."
)


def _audio_player(data: Json) -> Json:
    return _dict(_dict(data.get("context")).get("AudioPlayer"))


def _offset(value: object) -> int:
    return value if isinstance(value, int) and value > 0 else 0


def respond(data: Json, today: Callable[[], Today]) -> Json | None:
    """The skill's answer (None for AudioPlayer events that take no answer)."""
    request = _dict(data.get("request"))
    kind = str(request.get("type", ""))
    if kind == "AudioPlayer.PlaybackNearlyFinished":
        # Queue the day's next perek after this one
        token = str(request.get("token", ""))
        items = today().items
        ids = [str(i.recording_id) for i in items]
        if token in ids and ids.index(token) + 1 < len(items):
            following = items[ids.index(token) + 1]
            return {
                "version": "1.0",
                "response": {"directives": [_directive(following, after=token)]},
            }
        return None
    if kind.startswith("AudioPlayer.") or kind == "SessionEndedRequest":
        return None
    intent = ""
    if kind == "IntentRequest":
        intent = str(_dict(request.get("intent")).get("name", ""))
    if intent in ("AMAZON.PauseIntent", "AMAZON.StopIntent", "AMAZON.CancelIntent"):
        return _stop()
    if intent == "AMAZON.HelpIntent":
        return _speech(HELP, end=False)
    if intent == "AMAZON.ResumeIntent":
        player = _audio_player(data)
        token = str(player.get("token", ""))
        item = item_by_id(int(token)) if token.isdigit() else None
        if item is not None:
            return _play(item, "", _offset(player.get("offsetInMilliseconds")))
    if kind in ("LaunchRequest", "IntentRequest"):
        found = today()
        if not found.items:
            return _speech(
                "There's no perek today. Shabbat shalom."
                if found.resting
                else "There's no perek today. Try again tomorrow."
            )
        first = found.items[0]
        if found.resting:
            intro = (
                f"Today is {found.reason or 'a day of rest'}, so there's no new perek. "
                f"Here's a review: {first.spoken}."
            )
        else:
            rest = [i.spoken for i in found.items[1:]]
            intro = f"Today's perek: {first.spoken}." + (
                f" Then {' and '.join(rest)}." if rest else ""
            )
        return _play(first, intro)
    return _speech(HELP, end=False)
