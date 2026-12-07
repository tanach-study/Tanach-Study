"""What a class is about, as a feed item carries it: the staff-written
description, escaped (feed readers show the item description as HTML).
Empty when there is none, so an item keeps exactly today's text."""

from django.utils.html import escape


def about_html(description: str) -> str:
    text = description.strip()
    if not text:
        return ""
    return "<br />".join(
        escape(line.strip()) for line in text.splitlines() if line.strip()
    )
