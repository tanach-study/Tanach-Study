"""Telegram for the daily message (spec 75): sending, the webhook and linking.

Sending goes through the `TelegramSender` protocol: `BotApiSender` calls the Bot
API's sendMessage, `FakeTelegramSender` (tests and dry runs) only remembers.
Nothing runs unless TELEGRAM_ENABLED=1 and TELEGRAM_BOT_TOKEN is set (decision
D-40: whether to run a Telegram bot at all, and under which name).

Linking: the reminders page shows a t.me deep link whose /start parameter is a
short signed token naming the learner (Telegram allows 64 characters of
A-Z a-z 0-9 _ -, so not Django's `signing` format). The bot links the chat that
sends it. The webhook is checked with the secret Telegram echoes in
X-Telegram-Bot-Api-Secret-Token (set with setWebhook's secret_token).
"""

import datetime
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from typing import Protocol

import urllib3
from django.conf import settings
from django.utils import timezone

LINK_DAYS = 2


class TelegramSender(Protocol):
    def send_text(self, chat_id: str, text: str) -> str:
        """Send one message; returns Telegram's message id."""
        ...


@dataclass
class FakeTelegramSender:
    texts: list[tuple[str, str]] = field(default_factory=list)
    fail: bool = False

    def send_text(self, chat_id: str, text: str) -> str:
        if self.fail:
            raise RuntimeError("Telegram is down")
        self.texts.append((chat_id, text))
        return str(len(self.texts))


class BotApiSender:
    def __init__(self, token: str) -> None:
        self.token = token
        self.http = urllib3.PoolManager(timeout=urllib3.Timeout(connect=5, read=15))

    def send_text(self, chat_id: str, text: str) -> str:
        response = self.http.request(
            "POST",
            f"https://api.telegram.org/bot{self.token}/sendMessage",
            body=json.dumps(
                {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
            ),
            headers={"Content-Type": "application/json"},
        )
        if response.status != 200:
            raise RuntimeError(f"Telegram: HTTP {response.status}")
        data = response.json()
        result = data.get("result") if isinstance(data, dict) else None
        return str(result.get("message_id", "")) if isinstance(result, dict) else ""


def default_telegram_sender() -> TelegramSender:
    if not settings.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    return BotApiSender(settings.TELEGRAM_BOT_TOKEN)


def secret_ok(header: str) -> bool:
    secret = str(settings.TELEGRAM_WEBHOOK_SECRET)
    return bool(secret) and hmac.compare_digest(header.encode(), secret.encode())


@dataclass(frozen=True)
class TelegramUpdate:
    chat_id: str
    text: str
    private: bool


def parse_update(raw: bytes) -> TelegramUpdate | None:
    """The chat and text of a message update; None for anything else."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    message = data.get("message")
    if not isinstance(message, dict):
        return None
    chat = message.get("chat")
    text = message.get("text")
    if not isinstance(chat, dict) or not isinstance(text, str) or "id" not in chat:
        return None
    return TelegramUpdate(
        chat_id=str(chat["id"]), text=text[:2000], private=chat.get("type") == "private"
    )


def _mac(user_id: int, day: int) -> str:
    key = f"telegram-link:{settings.SECRET_KEY}".encode()
    return hmac.new(key, f"{user_id}:{day}".encode(), hashlib.sha256).hexdigest()[:24]


def _today(now: datetime.datetime | None = None) -> int:
    return (now or timezone.now()).date().toordinal()


def link_token(user_id: int, now: datetime.datetime | None = None) -> str:
    day = _today(now)
    return f"{user_id}_{day}_{_mac(user_id, day)}"


def read_link_token(token: str, now: datetime.datetime | None = None) -> int | None:
    """The user id a /start token names, if it is genuine and recent."""
    parts = token.split("_")
    if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    user_id, day = int(parts[0]), int(parts[1])
    if not 0 <= _today(now) - day <= LINK_DAYS:
        return None
    if not hmac.compare_digest(parts[2], _mac(user_id, day)):
        return None
    return user_id


def link_url(user_id: int) -> str:
    return f"https://t.me/{settings.TELEGRAM_BOT_NAME}?start={link_token(user_id)}"


def command_text(text: str) -> str:
    """Bot commands as plain words: "/stop" and "/stop@TanachStudyBot" → "stop"."""
    if text.startswith("/"):
        return text[1:].split("@", 1)[0].split(" ", 1)[0]
    return text
