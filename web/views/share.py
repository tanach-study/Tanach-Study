"""Share a pasuk as a card or a link (spec 57, S7), made for WhatsApp.

- /p/<sefer>/<perek>/<pasuk>/: a share landing with Open Graph tags (title, the
  pasuk, the branded image) for WhatsApp and Facebook's crawlers, the card, and
  a link to the perek; with script, people go straight on to the perek at the
  pasuk (#v11). Crawlers don't run script, so they stay for the tags.
- /p/<sefer>/<perek>/<pasuk>.svg: the card itself, 1200×630, Hebrew and
  English. An SVG, because we have no image library to shape Hebrew into a PNG
  (spec 57's fallback); og:image is the plain branded PNG.
- A class from a minute is the perek page's ?t=<seconds>&r=<recording> link.

Cards get printed and forwarded, so the Names follow the print rule (D-17):
print_safe for the Hebrew (ה׳), print_safe_english for the English (L-RD).
Nothing about the visitor is in a card. Both are public pages, cached by the
CDN, and 404s while SHARE_CARDS is off.
"""

import re

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.templatetags.static import static
from django.utils.html import escape

from tssite.ask.api import PasukText, pasuk
from tssite.core.paths import perek_path
from tssite.library.api import BOOKS, print_safe, print_safe_english

from .common import render_page

_BY_KEY = {book.key: book for book in BOOKS}
WIDTH, HEIGHT = 1200, 630
# Rough line lengths for the card's fonts (the SVG viewer does the shaping)
HEBREW_LINE, ENGLISH_LINE = 40, 74
HEBREW_LINES, ENGLISH_LINES = 4, 3


def enabled() -> bool:
    return bool(settings.SHARE_CARDS)


def share_base(sefer: str, perek: int) -> str:
    """The perek page's share prefix ("/p/shofetim/6/"), or "" while off."""
    return f"/p/{sefer}/{perek}/" if enabled() else ""


def _found(sefer: str, perek: int, verse: int) -> PasukText:
    if not enabled():
        raise Http404
    found = pasuk(sefer, perek, verse)
    if found is None:
        raise Http404
    return found


_MARKS = re.compile("[\u0591-\u05c7]")


def _length(text: str) -> int:
    """How wide a line looks: vowels and טעמים take no room of their own."""
    return len(_MARKS.sub("", text))


def wrap(text: str, width: int, most: int) -> list[str]:
    """Break `text` into at most `most` lines of about `width` letters, the
    last ending in "…" if the text runs over."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        if line and _length(line) + 1 + _length(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    if len(lines) > most:
        lines = lines[:most]
        lines[-1] = lines[-1].rstrip("׃.,;:") + "…"
    return lines


def _texts(found: PasukText) -> tuple[str, str]:
    return print_safe(found.hebrew), print_safe_english(found.english)


def _perek_url(found: PasukText) -> str:
    book = _BY_KEY[found.sefer]
    if book.file == "torah":
        # Torah perakim are taught by parasha
        return f"/parasha-study/sefarim/{found.sefer}/"
    return f"{perek_path(found.sefer, str(found.chapter))}#v{found.verse}"


def landing(request: HttpRequest, sefer: str, perek: int, verse: int) -> HttpResponse:
    found = _found(sefer, perek, verse)
    hebrew, english = _texts(found)
    site = settings.CONNECTOR_SITE_URL
    path = f"/p/{sefer}/{perek}/{verse}/"
    return render_page(
        request,
        "web/share/pasuk.html",
        {
            "page_title": f"{found.label} · Tanach Study",
            "label": found.label,
            "label_he": found.label_he,
            "hebrew": hebrew,
            "english": english,
            "description": f"{hebrew} — {english}"[:300],
            "share_url": f"{site}{path}",
            "card_url": f"{path[:-1]}.svg",
            "og_image": f"{site}{static('web/brand/share-card.png')}",
            "perek_url": _perek_url(found),
            "sefaria_url": found.sefaria,
        },
    )


def _text(x: int, y: int, size: int, fill: str, text: str, **extra: str) -> str:
    attrs = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in extra.items())
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}"{attrs}>{escape(text)}</text>'


def card(request: HttpRequest, sefer: str, perek: int, verse: int) -> HttpResponse:
    found = _found(sefer, perek, verse)
    hebrew, english = _texts(found)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{escape(found.label)}">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#F6EFE0"/>',
        f'<rect width="{WIDTH}" height="14" fill="#00748D"/>',
        # The ת mark (web/static/web/brand/icon.svg)
        '<g transform="translate(60 52) scale(.42)"><rect width="200" height="200" rx="46" fill="#00748D"/><g transform="translate(100 100) scale(1.1) translate(-98 -106)"><g fill="none" stroke="#F6EFE0" stroke-width="21" stroke-linecap="round" stroke-linejoin="round"><path d="M58 62 H126 Q148 62 148 84 V150"/><path d="M76 74 V124 Q76 148 48 150"/></g><circle cx="112" cy="110" r="9.5" fill="#F4D58A"/></g></g>',
        _text(
            160,
            100,
            34,
            "#0B3B45",
            "Tanach Study",
            font_family="'Source Sans 3', 'Source Sans Pro', Arial, sans-serif",
            font_weight="700",
        ),
        _text(
            1140,
            100,
            34,
            "#00748D",
            found.label_he,
            font_family="'Frank Ruhl Libre', 'David', 'Times New Roman', serif",
            direction="rtl",
            text_anchor="start",
            font_weight="700",
        ),
    ]
    y = 190
    for line in wrap(hebrew, HEBREW_LINE, HEBREW_LINES):
        parts.append(
            _text(
                1140,
                y,
                44,
                "#1A1A1A",
                line,
                font_family="'Frank Ruhl Libre', 'David', 'Times New Roman', serif",
                direction="rtl",
                text_anchor="start",
            )
        )
        y += 62
    y += 18
    for line in wrap(english, ENGLISH_LINE, ENGLISH_LINES):
        parts.append(
            _text(
                60,
                y,
                28,
                "#3A3A3A",
                line,
                font_family="'Source Sans 3', 'Source Sans Pro', Arial, sans-serif",
            )
        )
        y += 40
    parts += [
        _text(
            60,
            590,
            26,
            "#00748D",
            found.label,
            font_family="'Source Sans 3', Arial, sans-serif",
            font_weight="700",
        ),
        _text(
            1140,
            590,
            26,
            "#5A5A5A",
            "tanachstudy.com",
            font_family="'Source Sans 3', Arial, sans-serif",
            text_anchor="end",
        ),
        "</svg>",
    ]
    response = HttpResponse("".join(parts), content_type="image/svg+xml; charset=utf-8")
    response["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'"
    )
    return response
