"""Compile web/locale/<lang>/LC_MESSAGES/django.po into django.mo.

The deploy image has no GNU gettext (no msgfmt), so the compiled catalogs are
committed and a test checks that each is in step with its .po. This reads the
simple .po files this site uses: msgid and msgstr, comments, strings split over
lines. It does not do plurals or contexts.
"""

import ast
import struct
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


def parse_po(text: str) -> dict[str, str]:
    """The (msgid, msgstr) pairs of a .po file; untranslated ones are left out."""
    messages: dict[str, str] = {}
    msgid: str | None = None
    msgstr: str | None = None
    current: str | None = None

    def finish() -> None:
        nonlocal msgid, msgstr
        if msgid is not None and msgstr is not None and (msgstr or msgid == ""):
            messages[msgid] = msgstr
        msgid = msgstr = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if not line:
                finish()
            continue
        if line.startswith("msgid "):
            finish()
            msgid = ast.literal_eval(line[6:])
            current = "id"
        elif line.startswith("msgstr "):
            msgstr = ast.literal_eval(line[7:])
            current = "str"
        elif line.startswith('"'):
            piece = ast.literal_eval(line)
            if current == "id" and msgid is not None:
                msgid += piece
            elif current == "str" and msgstr is not None:
                msgstr += piece
        else:
            raise ValueError(f"cannot read this line of the .po file: {raw!r}")
    finish()
    return messages


def build_mo(messages: dict[str, str]) -> bytes:
    """The GNU .mo binary for `messages` (sorted by msgid, as the format asks)."""
    keys = sorted(messages)
    ids = b""
    strs = b""
    offsets: list[tuple[int, int, int, int]] = []
    for key in keys:
        encoded_id = key.encode("utf-8")
        encoded_str = messages[key].encode("utf-8")
        offsets.append((len(ids), len(encoded_id), len(strs), len(encoded_str)))
        ids += encoded_id + b"\0"
        strs += encoded_str + b"\0"
    count = len(keys)
    keystart = 7 * 4 + 16 * count
    valuestart = keystart + len(ids)
    table: list[int] = []
    for id_offset, id_length, _, _ in offsets:
        table += [id_length, id_offset + keystart]
    for _, _, str_offset, str_length in offsets:
        table += [str_length, str_offset + valuestart]
    header = struct.pack("<7I", 0x950412DE, 0, count, 7 * 4, 7 * 4 + count * 8, 0, 0)
    return header + struct.pack(f"<{len(table)}I", *table) + ids + strs


def compile_po(po_path: Path) -> bytes:
    return build_mo(parse_po(po_path.read_text(encoding="utf-8")))


class Command(BaseCommand):
    help = (
        "Compile web/locale/*/LC_MESSAGES/django.po into django.mo (no gettext needed)"
    )

    def handle(self, *args: object, **options: object) -> None:
        for locale_dir in settings.LOCALE_PATHS:
            for po_path in sorted(Path(locale_dir).glob("*/LC_MESSAGES/django.po")):
                mo_path = po_path.with_suffix(".mo")
                mo_path.write_bytes(compile_po(po_path))
                self.stdout.write(f"wrote {mo_path}")
