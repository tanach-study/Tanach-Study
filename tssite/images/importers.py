"""Import one picture from a free source by its web address (spec 41).

Wikimedia Commons (and PikiWiki, which is a Commons-style site), the Met (Open
Access, CC0) and the Library of Congress. Each source's answer is read into a
`SourcePicture` that carries the licence, author and source link exactly as the
source states them. Anything that is not clearly free is refused with a message
that says why (D-3: BiblePlaces, the IAA and the Israel Museum are link-outs only).

Nothing here touches the network by itself: the page address is turned into an
API address, and a `Fetcher` (a Protocol) gets it. The real fetcher is only used
by the staff command and the admin page; the tests use a fake with answers that
were saved from the real APIs. A picture comes in `pending`; a person reviews it.
"""

import html
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Protocol
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

from django.db import transaction
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tssite.images.importer import find_book
from tssite.images.models import Image, ImageUse
from tssite.images.storage import KEY_PREFIX, ImageStore
from tssite.library.api import parse_reference

USER_AGENT = "TanachStudy-ImageImport/1.0 (staff tool; https://tanachstudy.com)"
MAX_BYTES = 40 * 1024 * 1024
CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"
PD_URL = "https://creativecommons.org/publicdomain/mark/1.0/"


class NotFree(Exception):
    """The source says the picture is not under a licence we accept."""


class BadSource(Exception):
    """The address is not one we know, or the source's answer is not what we expect."""


class Fetcher(Protocol):
    def get_json(self, url: str) -> bytes: ...

    def get_bytes(self, url: str) -> bytes: ...


class UrlFetcher:
    """The real fetcher: plain HTTPS GET with a named user agent. Staff tools only."""

    def _get(self, url: str) -> bytes:
        if urlsplit(url).scheme != "https":
            raise BadSource(f"Only https addresses are fetched: {url}")
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=30) as response:
            data: bytes = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise BadSource(f"{url} is larger than {MAX_BYTES // 1024 // 1024} MB")
        return data

    def get_json(self, url: str) -> bytes:
        return self._get(url)

    def get_bytes(self, url: str) -> bytes:
        return self._get(url)


@dataclass(frozen=True)
class SourcePicture:
    ref: str
    title: str
    author: str
    licence: str
    licence_name: str
    licence_url: str
    source_name: str
    source_url: str
    file_url: str
    width: int
    height: int
    description: str
    attribution: str
    extension: str


# --- licences --------------------------------------------------------------

_CC_BY = re.compile(r"^CC[ -]BY[ -](\d\.\d)$", re.IGNORECASE)
_CC_BY_SA = re.compile(r"^CC[ -]BY[ -]SA[ -](\d\.\d)$", re.IGNORECASE)
_PD = re.compile(r"^(public domain|pd\b|no known copyright|cc[ -]pdm)", re.IGNORECASE)
_CC0 = re.compile(r"^(cc0|cc[ -]zero)", re.IGNORECASE)


def licence_from_name(name: str) -> tuple[str, str, str]:
    """(key, name, url) for a licence as written ("CC BY-SA 4.0", "Public domain").

    Raises `NotFree` for anything that is not public domain, CC0, CC BY or CC BY-SA
    in one of the versions the library knows (non-commercial and no-derivative
    licences are refused; CC BY-NC-SA waits for D-3)."""
    text = " ".join(name.split())
    if _CC0.match(text):
        return "CC0", "CC0 1.0", CC0_URL
    if _PD.match(text):
        return "PD", "Public domain", PD_URL
    for pattern, prefix, path in (
        (_CC_BY_SA, "CC-BY-SA-", "by-sa"),
        (_CC_BY, "CC-BY-", "by"),
    ):
        match = pattern.match(text)
        if match:
            version = match.group(1)
            key = f"{prefix}{version}"
            if key in Image.Licence.values:
                shown = key.replace("CC-BY-SA-", "CC BY-SA ").replace(
                    "CC-BY-", "CC BY "
                )
                return (
                    key,
                    shown,
                    f"https://creativecommons.org/licenses/{path}/{version}/",
                )
    raise NotFree(
        f"Licence {text!r} is not one the library accepts (public domain, CC0, "
        "CC BY and CC BY-SA only). Non-commercial licences wait for decision D-3; "
        "BiblePlaces, the IAA and the Israel Museum are links only."
    )


def _plain(markup: str) -> str:
    text = re.sub(r"<[^>]+>", "", markup)
    return " ".join(html.unescape(text).split())


def _attribution(author: str, licence_name: str, source: str, url: str) -> str:
    return f"{author}, {licence_name.lower() if licence_name == 'Public domain' else licence_name}, via {source}: {url}"


# --- Wikimedia Commons -----------------------------------------------------


class _Meta(BaseModel):
    model_config = ConfigDict(extra="ignore")
    value: str | float | int = ""


class _CommonsInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    url: str = ""
    descriptionurl: str = ""
    width: int = 0
    height: int = 0
    extmetadata: dict[str, _Meta] = Field(default_factory=dict)


class _CommonsPage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = ""
    missing: bool = False
    imageinfo: list[_CommonsInfo] = Field(default_factory=list)


class _CommonsQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    pages: list[_CommonsPage] = Field(default_factory=list)


class _CommonsAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    query: _CommonsQuery = Field(default_factory=_CommonsQuery)


def commons_api_url(page_url: str) -> str:
    """The imageinfo API address for a `.../wiki/File:Name.jpg` page."""
    parts = urlsplit(page_url)
    if not parts.path.startswith("/wiki/File:"):
        raise BadSource(
            f"Not a file page: {page_url} (expected .../wiki/File:Name.jpg)"
        )
    title = unquote(parts.path.removeprefix("/wiki/"))
    return (
        f"https://{parts.netloc}/w/api.php?action=query&titles={quote(title)}"
        "&prop=imageinfo&iiprop=url%7Cextmetadata%7Csize%7Cmime&format=json&formatversion=2"
    )


def parse_commons(raw: bytes, page_url: str) -> SourcePicture:
    try:
        answer = _CommonsAnswer.model_validate_json(raw)
    except ValidationError as error:
        raise BadSource("Commons answered in a shape we do not know") from error
    pages = [p for p in answer.query.pages if p.imageinfo and not p.missing]
    if not pages:
        raise BadSource(f"No such file on Commons: {page_url}")
    page, info = pages[0], pages[0].imageinfo[0]
    meta = {key: str(value.value) for key, value in info.extmetadata.items()}
    licence_text = meta.get("LicenseShortName", "") or meta.get("UsageTerms", "")
    if not licence_text:
        raise NotFree("Commons gives no licence for this file; not imported.")
    key, name, url = licence_from_name(licence_text)
    author = _plain(meta.get("Artist", "")) or "Unknown author"
    title = _plain(meta.get("ObjectName", "")) or page.title.removeprefix("File:")
    source_url = info.descriptionurl or page_url
    filename = page.title.removeprefix("File:").replace(" ", "_")
    host = urlsplit(page_url).netloc
    source_name = "Wikimedia Commons" if "commons" in host else host
    return SourcePicture(
        ref=f"commons:{filename}",
        title=title,
        author=author,
        licence=key,
        licence_name=name,
        licence_url=meta.get("LicenseUrl", "").strip() or url,
        source_name=source_name,
        source_url=source_url,
        file_url=info.url,
        width=info.width,
        height=info.height,
        description=_plain(meta.get("ImageDescription", "")),
        attribution=_attribution(author, name, source_name, source_url),
        extension=PurePosixPath(filename).suffix.lower() or ".jpg",
    )


# --- The Metropolitan Museum of Art (Open Access) --------------------------


class _MetObject(BaseModel):
    model_config = ConfigDict(extra="ignore")
    objectID: int = 0
    isPublicDomain: bool = False
    primaryImage: str = ""
    title: str = ""
    artistDisplayName: str = ""
    culture: str = ""
    objectDate: str = ""
    objectURL: str = ""


def met_api_url(page_url: str) -> str:
    match = re.search(r"/search/(\d+)", urlsplit(page_url).path) or re.search(
        r"/objects/(\d+)", urlsplit(page_url).path
    )
    if not match:
        raise BadSource(f"Not a Met object address: {page_url}")
    return f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{match.group(1)}"


def parse_met(raw: bytes, page_url: str) -> SourcePicture:
    try:
        item = _MetObject.model_validate_json(raw)
    except ValidationError as error:
        raise BadSource("The Met answered in a shape we do not know") from error
    if not item.isPublicDomain:
        raise NotFree(
            "The Met does not mark this object as Open Access (CC0); not imported."
        )
    if not item.primaryImage:
        raise BadSource("The Met has no image for this object.")
    author = item.artistDisplayName or "The Metropolitan Museum of Art"
    source_url = item.objectURL or page_url
    suffix = PurePosixPath(urlsplit(item.primaryImage).path).suffix.lower() or ".jpg"
    return SourcePicture(
        ref=f"met:{item.objectID}",
        title=item.title,
        author=author,
        licence="CC0",
        licence_name="CC0 1.0",
        licence_url=CC0_URL,
        source_name="The Metropolitan Museum of Art (Open Access)",
        source_url=source_url,
        file_url=item.primaryImage,
        width=0,
        height=0,
        description=", ".join(x for x in (item.culture, item.objectDate) if x),
        attribution=f"{author}, CC0, via The Metropolitan Museum of Art: {source_url}",
        extension=suffix,
    )


# --- Library of Congress ---------------------------------------------------


class _LocItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = ""
    contributor_names: list[str] = Field(default_factory=list)
    rights: list[str] = Field(default_factory=list)
    rights_advisory: list[str] = Field(default_factory=list)
    image_url: list[str] = Field(default_factory=list)
    id: str = ""
    url: str = ""


class _LocAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    item: _LocItem = Field(default_factory=_LocItem)


_LOC_FREE = re.compile(
    r"no known (copyright )?restrictions|public domain|no known copyright",
    re.IGNORECASE,
)


def loc_api_url(page_url: str) -> str:
    parts = urlsplit(page_url)
    if parts.netloc not in ("www.loc.gov", "loc.gov"):
        raise BadSource(f"Not a Library of Congress address: {page_url}")
    return f"https://www.loc.gov{parts.path}?fo=json"


def parse_loc(raw: bytes, page_url: str) -> SourcePicture:
    try:
        item = _LocAnswer.model_validate_json(raw).item
    except ValidationError as error:
        raise BadSource(
            "The Library of Congress answered in a shape we do not know"
        ) from error
    rights = " ".join([*item.rights_advisory, *item.rights])
    if not _LOC_FREE.search(rights):
        raise NotFree(
            "The Library of Congress record does not say 'no known restrictions' "
            "or 'public domain'; not imported. Check the rights statement by hand."
        )
    if not item.image_url:
        raise BadSource("The Library of Congress record has no image address.")
    author = "; ".join(item.contributor_names) or "Library of Congress"
    source_url = page_url
    # The last address is the largest rendition
    file_url = item.image_url[-1]
    suffix = PurePosixPath(urlsplit(file_url).path).suffix.lower() or ".jpg"
    ref = urlsplit(page_url).path.strip("/").replace("/", "-")
    return SourcePicture(
        ref=f"loc:{ref}",
        title=item.title,
        author=author,
        licence="PD",
        licence_name="Public domain",
        licence_url=PD_URL,
        source_name="Library of Congress",
        source_url=source_url,
        file_url=file_url,
        width=0,
        height=0,
        description="",
        attribution=f"{author}, public domain, via the Library of Congress: {source_url}",
        extension=suffix,
    )


# --- by address ------------------------------------------------------------


def fetch_picture(url: str, fetcher: Fetcher) -> SourcePicture:
    """Read the picture's metadata from its source (no file yet)."""
    host = urlsplit(url).netloc.lower()
    if host.endswith("wikimedia.org") or host.endswith("wikipedia.org"):
        return parse_commons(fetcher.get_json(commons_api_url(url)), url)
    if host.endswith("metmuseum.org"):
        return parse_met(fetcher.get_json(met_api_url(url)), url)
    if host.endswith("loc.gov"):
        return parse_loc(fetcher.get_json(loc_api_url(url)), url)
    raise BadSource(
        f"Not a source we import from: {host or url!r}. Free sources: Wikimedia "
        "Commons, the Met (Open Access) and the Library of Congress."
    )


_PASSAGE = re.compile(
    r"^(?P<book>.+?)\s+(?P<chapter>\d+):(?P<start>\d+)(?:-(?P<end>\d+))?$"
)


def parse_passage(text: str) -> tuple[str, int, int, int]:
    """("Judges", 6, 11, 11) from "Judges 6:11"; "Isaiah 5:2-4" has a range."""
    match = _PASSAGE.match(" ".join(text.split()))
    if not match:
        raise BadSource(
            f"Not a passage: {text!r} (write it as 'Judges 6:11' or 'Isaiah 5:2-4')"
        )
    chapter, start = int(match["chapter"]), int(match["start"])
    end = int(match["end"] or start)
    refs = parse_reference(f"{match['book']} {chapter}:{start}")
    if not refs or end < start:
        raise BadSource(f"No such passage: {text!r}")
    return refs[0].book.english, chapter, start, end


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-")[:80] or "picture"


def import_from_url(
    url: str,
    fetcher: Fetcher,
    store: ImageStore,
    *,
    passages: list[str] | None = None,
) -> tuple[Image, bool]:
    """Import one picture and attach it to `passages`; (picture, created).

    The picture is `pending` and each use `suggested`. A picture already in the
    library (same source ref) is left as it is and only gets the new passages."""
    wanted = [parse_passage(text) for text in passages or []]
    books = {}
    for name, *_ in wanted:
        book = find_book(name)
        if book is None:
            raise BadSource(f"No book {name!r} in the library.")
        books[name] = book
    picture = fetch_picture(url, fetcher)
    existing = Image.objects.filter(ref=picture.ref).first()
    created = existing is None
    if existing is None:
        data = fetcher.get_bytes(picture.file_url)
        key = f"{KEY_PREFIX}{picture.ref.split(':')[0]}/{_slug(picture.ref.split(':', 1)[1])}"
        if not key.lower().endswith(picture.extension):
            key += picture.extension
        with transaction.atomic():
            image = Image.objects.create(
                ref=picture.ref,
                cdn_key=key,
                width=picture.width,
                height=picture.height,
                title_en=picture.title,
                description=picture.description,
                author=picture.author,
                licence=picture.licence,
                licence_name=picture.licence_name,
                licence_url=picture.licence_url,
                source_name=picture.source_name,
                source_url=picture.source_url,
                file_url=picture.file_url,
                attribution=picture.attribution,
                kind=Image.Kind.PHOTO.value,
            )
            store.put(key, data)
    else:
        image = existing
    for name, chapter, start, end in wanted:
        ImageUse.objects.get_or_create(
            image=image,
            book=books[name],
            chapter=chapter,
            verse_start=start,
            verse_end=end,
        )
    return image, created
