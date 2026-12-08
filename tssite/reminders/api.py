"""The public surface of `tssite.reminders`: the daily email reminder.

It sits above `tssite.progress` so it can read a learner's settings, schedule
and streak.
"""

from tssite.reminders.compose import reminder_email, unsubscribe_url
from tssite.reminders.daily import (
    RunReport,
    can_email,
    has_verified_email,
    send_due_reminders,
    send_time,
)
from tssite.reminders.friday import friday_email, send_due_friday_packets
from tssite.reminders.friday import send_day as friday_send_day
from tssite.reminders.inbound import (
    answer_pending,
    handle_message,
    parse_intent,
    prune_bodies,
)
from tssite.reminders.models import (
    Channel,
    InboundMessage,
    OutboundMessage,
    ReaderSubscription,
)
from tssite.reminders.reader import (
    reader_email,
    reader_send_day,
    send_due_reader,
)
from tssite.reminders.senders import DjangoSender, EmailSender, SesSender
from tssite.reminders.weekly import listened, send_day, send_due_weekly, weekly_email
from tssite.reminders.whatsapp import (
    CloudApiSender,
    FakeSender,
    Incoming,
    StatusUpdate,
    WhatsAppSender,
    default_whatsapp_sender,
    normalize_number,
    parse_webhook,
    signature_ok,
)
from tssite.reminders.whatsapp_daily import apply_status, send_due_whatsapp

__all__ = [
    "Channel",
    "CloudApiSender",
    "DjangoSender",
    "EmailSender",
    "FakeSender",
    "InboundMessage",
    "Incoming",
    "OutboundMessage",
    "ReaderSubscription",
    "RunReport",
    "SesSender",
    "StatusUpdate",
    "WhatsAppSender",
    "answer_pending",
    "apply_status",
    "can_email",
    "default_whatsapp_sender",
    "friday_email",
    "friday_send_day",
    "handle_message",
    "has_verified_email",
    "listened",
    "normalize_number",
    "parse_intent",
    "parse_webhook",
    "prune_bodies",
    "reader_email",
    "reader_send_day",
    "reminder_email",
    "send_day",
    "send_due_friday_packets",
    "send_due_reader",
    "send_due_reminders",
    "send_due_weekly",
    "send_due_whatsapp",
    "send_time",
    "signature_ok",
    "unsubscribe_url",
    "weekly_email",
]
