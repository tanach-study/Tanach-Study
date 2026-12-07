"""How a reminder leaves: through Django's email backend, or Amazon SES.

`settings.REMINDER_SENDER` picks one ("django" or "ses"). Both take the same
`EmailMultiAlternatives`, so the message (text, HTML, List-Unsubscribe
headers) is built once; SES gets it as a raw MIME message.
"""

from typing import Protocol

import boto3
from django.conf import settings
from django.core.mail import EmailMultiAlternatives


class EmailSender(Protocol):
    def send(self, message: EmailMultiAlternatives) -> None: ...


class DjangoSender:
    """Send through settings.EMAIL_BACKEND (console in development, locmem in
    tests, SMTP if configured)."""

    def send(self, message: EmailMultiAlternatives) -> None:
        message.send(fail_silently=False)


class SesSender:
    """Send with Amazon SES's v2 API, using the server's AWS credentials."""

    def __init__(self) -> None:
        self.client = boto3.client("sesv2", region_name=settings.REMINDER_SES_REGION)

    def send(self, message: EmailMultiAlternatives) -> None:
        options: dict[str, object] = {
            "FromEmailAddress": message.from_email,
            "Destination": {"ToAddresses": list(message.to)},
            "Content": {"Raw": {"Data": message.message().as_bytes()}},
        }
        if settings.REMINDER_SES_CONFIGURATION_SET:
            options["ConfigurationSetName"] = settings.REMINDER_SES_CONFIGURATION_SET
        self.client.send_email(**options)


def default_sender() -> EmailSender:
    if settings.REMINDER_SENDER == "ses":
        return SesSender()
    return DjangoSender()
