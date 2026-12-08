"""AI illustrations (spec 43, J26d): made outside the site, uploaded with a record of how.

The site never makes one: no image model is called from here and none is wired in.
Someone makes the picture with any tool, then `add_ai_image` (or the admin) records it
with the prompt, the tool and the date it was made. From then on:

- it is kind "ai" and **always sensitive** (`Image.save` enforces it), so only a member
  of the Image reviewers group can approve it (`review.approve`, decision D-2);
- it shows last, after real photos, with the badge "Illustration made with AI" and a
  line saying it is not a photograph of a real object;
- `check_policy` looks at the title, caption and prompt for what decision D-27 is still
  to settle (the Mikdash and its vessels; the faces of prophets or forefathers) and, if
  it finds anything, flags the picture for the rav ("ai-policy") with the reasons. It
  is a safety net for the reviewer, not the policy itself: D-27 is Jesse's and the
  rav's to make, and until then every AI picture waits for a reviewer anyway.
"""

import datetime
import re
import struct
from dataclasses import dataclass

from django.db import transaction

from tssite.images.importer import find_book
from tssite.images.importers import BadSource, parse_passage
from tssite.images.models import Image, ImageUse
from tssite.images.storage import KEY_PREFIX, ImageStore

LICENCE_NAME = "Made with AI for Tanach Study"
POLICY_FLAG = "ai-policy"

# D-27 (open): what the picture may not show without the reviewer's explicit approval
_MIKDASH = re.compile(
    r"\b(beit ha-?mikdash|bet ha-?mikdash|temple|mikdash|mishkan|tabernacle|holy of holies"
    r"|ark of the covenant|menorah|altar|kohen gadol|high priest|breastplate)\b"
    r"|בית המקדש|מקדש|משכן|ארון|מנורה|מזבח|כלי המקדש|כהן גדול",
    re.IGNORECASE,
)
_FACES = re.compile(
    r"\b(face of|faces of|portrait of|moses|moshe|aaron|aharon|abraham|avraham|isaac"
    r"|yitzchak|jacob|yaakov|joseph|yosef|david|samuel|elijah|eliyahu|isaiah|jeremiah"
    r"|ezekiel|prophet|patriarch|matriarch|forefather|sarah|rivka|rachel|leah)\b"
    r"|משה|אהרן|אברהם|יצחק|יעקב|יוסף|דוד|שמואל|אליהו|ישעיהו|ירמיהו|יחזקאל|נביא|אבות|אמהות",
    re.IGNORECASE,
)


def check_policy(*texts: str) -> list[str]:
    """Why the rav should look twice at an AI picture described by `texts`."""
    joined = " ".join(texts)
    reasons = []
    if _MIKDASH.search(joined):
        reasons.append("may show the Mikdash or its vessels (D-27)")
    if _FACES.search(joined):
        reasons.append("may show a prophet or forefather (D-27)")
    return reasons


def image_size(data: bytes) -> tuple[int, int]:
    """(width, height) of a PNG or JPEG, read from its header (no image library)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return width, height
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            length = struct.unpack(">H", data[i + 2 : i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[i + 5 : i + 9])
                return width, height
            i += 2 + length
    raise BadSource("The file is not a PNG or JPEG picture.")


@dataclass(frozen=True)
class AiPicture:
    data: bytes
    title: str
    prompt: str
    model: str  # the tool and version it was made with
    made_on: datetime.date
    caption: str = ""


def add_ai_image(
    picture: AiPicture, store: ImageStore, *, passages: list[str] | None = None
) -> Image:
    """Record an uploaded AI illustration, pending review, and attach it to `passages`.

    Refuses a picture without its prompt, tool and date: the reviewer needs all three."""
    for label, value in (
        ("title", picture.title),
        ("prompt", picture.prompt),
        ("tool/model", picture.model),
    ):
        if not value.strip():
            raise BadSource(f"An AI picture needs its {label}.")
    width, height = image_size(picture.data)
    extension = ".png" if picture.data[:4] == b"\x89PNG" else ".jpg"
    wanted = [parse_passage(text) for text in passages or []]
    books = {}
    for name, *_ in wanted:
        book = find_book(name)
        if book is None:
            raise BadSource(f"No book {name!r} in the library.")
        books[name] = book
    slug = re.sub(r"[^a-z0-9]+", "-", picture.title.lower()).strip("-")[:60] or "ai"
    ref = f"ai:{picture.made_on.isoformat()}-{slug}"
    if Image.objects.filter(ref=ref).exists():
        raise BadSource(f"{ref} is already in the library.")
    key = f"{KEY_PREFIX}ai/{picture.made_on.isoformat()}-{slug}{extension}"
    reasons = check_policy(picture.title, picture.caption, picture.prompt)
    with transaction.atomic():
        image = Image.objects.create(
            ref=ref,
            cdn_key=key,
            width=width,
            height=height,
            title_en=picture.title,
            description=picture.caption,
            author=f"AI ({picture.model})",
            licence=Image.Licence.PERMISSION,
            licence_name=LICENCE_NAME,
            source_name="Tanach Study",
            kind=Image.Kind.AI.value,
            sensitive=True,
            ai_model=picture.model,
            ai_prompt=picture.prompt,
            ai_made_on=picture.made_on,
            rav_flag_type=POLICY_FLAG if reasons else "",
            rav_flag_note="; ".join(reasons),
        )
        store.put(key, picture.data)
        for name, chapter, start, end in wanted:
            ImageUse.objects.get_or_create(
                image=image,
                book=books[name],
                chapter=chapter,
                verse_start=start,
                verse_end=end,
            )
    return image
