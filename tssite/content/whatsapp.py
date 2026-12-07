"""The WhatsApp copy of a daily post: *bold* title, line breaks, the perek links,
and a right-to-left mark around Hebrew words inside English sentences so the
punctuation stays where it belongs."""

import re

RLM = "\u200f"
LRM = "\u200e"
_HEBREW_RUN = re.compile(
    r"[\u0590-\u05ff][\u0590-\u05ff\u200f\s'\"׳״־-]*[\u0590-\u05ff]|[\u0590-\u05ff]"
)


def mark_hebrew(line: str) -> str:
    """Wrap each Hebrew run of a mostly English line in RLM...RLM; a line that
    is all Hebrew is left alone (WhatsApp sets its direction itself)."""
    letters = len(re.findall(r"[\u0590-\u05ff]", line))
    latin = len(re.findall(r"[A-Za-z]", line))
    if not letters or letters >= latin:
        return line
    return _HEBREW_RUN.sub(lambda m: f"{RLM}{m.group(0)}{RLM}", line)


def compose(
    title: str, body_en: str, body_he: str, links: list[tuple[str, str]]
) -> str:
    """The message: title, English, Hebrew, then "label: url" lines."""
    parts: list[str] = []
    if title.strip():
        parts.append(f"*{mark_hebrew(title.strip())}*")
    for body in (body_en, body_he):
        if body.strip():
            parts.append(
                "\n".join(mark_hebrew(line) for line in body.strip().splitlines())
            )
    if links:
        parts.append("\n".join(f"{mark_hebrew(label)}: {url}" for label, url in links))
    return "\n\n".join(parts) + "\n"
