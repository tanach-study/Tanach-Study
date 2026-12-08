"""What was sent to a learner and what came back.

`OutboundMessage` is one message on one channel (email today; WhatsApp and
others in release 3). `InboundMessage` is a reply. Replies from numbers that do
not belong to a learner keep only a salted hash of the number. Message bodies
are kept for 90 days (`prune_messages`, spec 22), and a learner's deleted
account takes their outbound rows with it and empties their inbound bodies.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils.timezone import now


class Channel(models.TextChoices):
    EMAIL = "email", "Email"
    WHATSAPP = "whatsapp", "WhatsApp"
    TELEGRAM = "telegram", "Telegram"
    SMS = "sms", "SMS"


class OutboundMessage(models.Model):
    class Kind(models.TextChoices):
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"
        TEST = "test", "Test"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        DELIVERED = "delivered", "Delivered"
        READ = "read", "Read"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="outbound_messages",
        on_delete=models.CASCADE,
    )
    channel = models.CharField(max_length=16, choices=Channel.choices)
    kind = models.CharField(
        max_length=16, choices=Kind.choices, default=Kind.DAILY, db_default=Kind.DAILY
    )
    # The learner's local date the message is for
    day = models.DateField(null=True, blank=True)
    provider_id = models.CharField(
        max_length=128, blank=True, default="", db_default=""
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.QUEUED,
        db_default=Status.QUEUED,
    )
    error = models.TextField(blank=True, default="", db_default="")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["user", "channel", "kind", "day"], name="outbound_lookup"
            )
        ]

    def __str__(self) -> str:
        return f"{self.channel} {self.kind} to {self.user_id} ({self.status})"


class InboundMessage(models.Model):
    class Intent(models.TextChoices):
        DONE = "done", "Done"
        QUESTION = "question", "Question"
        STOP = "stop", "Stop"
        HELP = "help", "Help"
        UNKNOWN = "unknown", "Unknown"

    id = models.BigAutoField(primary_key=True)
    channel = models.CharField(max_length=16, choices=Channel.choices)
    # A salted hash, never the number itself, for senders we do not know
    from_number_hash = models.CharField(
        max_length=64, blank=True, default="", db_default=""
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="inbound_messages",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    body = models.TextField(blank=True, default="", db_default="")
    parsed_intent = models.CharField(
        max_length=16,
        choices=Intent.choices,
        default=Intent.UNKNOWN,
        db_default=Intent.UNKNOWN,
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.channel} from {self.user_id or 'unknown'} ({self.parsed_intent})"


@receiver(pre_delete, sender=settings.AUTH_USER_MODEL)
def wipe_inbound_bodies(
    sender: type[models.Model], instance: models.Model, **kwargs: object
) -> None:
    """Deleting an account empties what the learner sent us. (The rows stay, with
    no user, as a count of what arrived; the foreign key is SET_NULL.)"""
    InboundMessage.objects.filter(user_id=instance.pk).update(body="")


class ReaderSubscription(models.Model):
    """A learner's weekly Shabbat reader (spec 68): the writers and topics they
    picked and the languages they read. Off until they turn it on."""

    class Language(models.TextChoices):
        ENGLISH = "en", "English"
        HEBREW = "he", "Hebrew"
        BOTH = "both", "Hebrew and English"

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="reader_subscription",
        on_delete=models.CASCADE,
    )
    enabled = models.BooleanField(default=False, db_default=False)
    sources = models.ManyToManyField(
        "tssite.ReaderSource", blank=True, related_name="+"
    )
    # Empty = every topic
    topics = models.JSONField(default=list, blank=True)
    language = models.CharField(
        max_length=4,
        choices=Language.choices,
        default=Language.BOTH,
        db_default=Language.BOTH,
    )
    unsubscribe_token = models.UUIDField(default=uuid.uuid4, unique=True)
    last_sent_on = models.DateField(null=True, blank=True)

    def __str__(self) -> str:
        return f"Shabbat reader for user {self.user_id}"
