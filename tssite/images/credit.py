"""The credit line under a picture: "Author · Licence · Source".

Every picture shows one, always visible (not only on hover), because CC BY and
CC BY-SA require the credit to be shown. A picture that was cropped or otherwise
changed says so ("adapted"), which CC BY-SA also requires.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit

from tssite.images.models import LICENCE_NAMES, Image


@dataclass(frozen=True)
class CreditLine:
    author: str
    licence_name: str
    licence_url: str
    source_name: str
    source_url: str
    adaptation: str

    @property
    def text(self) -> str:
        """The plain-text form, for alt text, exports and tests."""
        parts = [self.author, self.licence_name, self.source_name]
        line = " \u00b7 ".join(part for part in parts if part)
        return f"{line} ({self.adaptation})" if self.adaptation else line


def safe_url(url: str) -> str:
    """`url` if it is an http(s) address, else "" (nothing else becomes a link)."""
    parts = urlsplit(url.strip())
    if parts.scheme in ("http", "https") and parts.netloc:
        return url.strip()
    return ""


def credit_line(image: Image) -> CreditLine:
    return CreditLine(
        author=image.author.strip() or "Unknown author",
        licence_name=image.licence_name.strip()
        or LICENCE_NAMES.get(image.licence, image.licence),
        licence_url=safe_url(image.licence_url),
        source_name=image.source_name.strip(),
        source_url=safe_url(image.source_url),
        adaptation=image.adaptation_note.strip(),
    )
