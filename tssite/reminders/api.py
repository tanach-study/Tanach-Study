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
from tssite.reminders.models import Channel, InboundMessage, OutboundMessage
from tssite.reminders.senders import DjangoSender, EmailSender, SesSender

__all__ = [
    "Channel",
    "DjangoSender",
    "EmailSender",
    "InboundMessage",
    "OutboundMessage",
    "RunReport",
    "SesSender",
    "can_email",
    "has_verified_email",
    "reminder_email",
    "send_due_reminders",
    "send_time",
    "unsubscribe_url",
]
