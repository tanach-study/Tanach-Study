"""3D models from Sketchfab (spec 45): only models under a free licence.

A model is an `Image` of kind `3d-still` whose `cdn_key` is `sketchfab:<model id>`
(32 hex characters; no schema change), whose `source_url` is the model's page and
whose poster picture (a still of the model, copied to our own CDN when the model is
imported) is `thumb_cdn_key`. The page shows the poster and the credit; the viewer
(an iframe on sketchfab.com) is created only when a visitor taps the poster, so no
request reaches Sketchfab, and no Sketchfab script runs, before that.

Accepted licences: CC0, CC BY and CC BY-SA (Sketchfab's `cc0`, `by`, `by-sa`). Its
standard licence, editorial, and every NonCommercial or NoDerivatives licence are
refused, like the rest of the library (D-3). The IAA's models need permission and are
not imported.
"""

import re
from dataclasses import dataclass
from typing import Final

from django.db import transaction
from pydantic import BaseModel, ConfigDict, ValidationError

from tssite.images.importer import find_book
from tssite.images.importers import (
    BadSource,
    Fetcher,
    NotFree,
    parse_passage,
)
from tssite.images.models import Image, ImageUse
from tssite.images.storage import KEY_PREFIX, ImageStore

PREFIX: Final = "sketchfab:"
EMBED_HOST: Final = "https://sketchfab.com"
_ID = re.compile(r"^[0-9a-f]{32}$")
_IN_URL = re.compile(
    r"^https://sketchfab\.com/(?:[a-z]{2}/)?(?:3d-models/(?:[^/?#]*-)?|models/)([0-9a-f]{32})(?:[/?#].*)?$"
)
# Sketchfab's licence slug -> (library key, shown name)
_ACCEPTED: Final = {
    "cc0": ("CC0", "CC0 1.0"),
    "by": ("CC-BY-4.0", "CC BY 4.0"),
    "by-sa": ("CC-BY-SA-4.0", "CC BY-SA 4.0"),
}


def model_id(image: Image) -> str:
    """The Sketchfab model id of a 3D picture, or "" for anything else (or a bad key)."""
    if image.kind != Image.Kind.STILL_3D.value or not image.cdn_key.startswith(PREFIX):
        return ""
    uid = image.cdn_key.removeprefix(PREFIX)
    return uid if _ID.match(uid) else ""


def embed_url(uid: str) -> str:
    """The viewer's address: the model's embed page, no autostart, no tracking."""
    if not _ID.match(uid):
        raise ValueError(f"Not a Sketchfab model id: {uid!r}")
    return f"{EMBED_HOST}/models/{uid}/embed?dnt=1"


def parse_model_ref(text: str) -> str:
    """The model id from a model page address or from the bare id."""
    text = text.strip()
    if _ID.match(text):
        return text
    match = _IN_URL.match(text)
    if not match:
        raise BadSource(
            f"Not a Sketchfab model address: {text!r} "
            "(use https://sketchfab.com/3d-models/<name>-<id> or the 32-character id)"
        )
    return match.group(1)


def api_url(uid: str) -> str:
    return f"https://api.sketchfab.com/v3/models/{uid}"


class _Licence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    slug: str = ""
    label: str = ""
    url: str = ""


class _User(BaseModel):
    model_config = ConfigDict(extra="ignore")

    displayName: str = ""
    profileUrl: str = ""


class _Thumb(BaseModel):
    model_config = ConfigDict(extra="ignore")

    url: str
    width: int = 0
    height: int = 0


class _Thumbs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    images: list[_Thumb] = []


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")

    uid: str
    name: str = ""
    description: str = ""
    viewerUrl: str = ""
    license: _Licence | None = None
    user: _User = _User()
    thumbnails: _Thumbs = _Thumbs()


@dataclass(frozen=True)
class SketchfabModel:
    uid: str
    title: str
    description: str
    author: str
    author_url: str
    licence: str
    licence_name: str
    licence_url: str
    page_url: str
    poster_url: str
    poster_width: int
    poster_height: int

    @property
    def ref(self) -> str:
        return f"{PREFIX}{self.uid}"


def parse_model(raw: bytes) -> SketchfabModel:
    """Read the Data API's answer for one model; `NotFree` unless it is CC0, CC BY
    or CC BY-SA."""
    try:
        model = _Model.model_validate_json(raw)
    except ValidationError as error:
        raise BadSource(
            f"Not a Sketchfab model answer: {error.errors()[0]['msg']}"
        ) from error
    if not _ID.match(model.uid):
        raise BadSource(f"Sketchfab sent an odd model id: {model.uid!r}")
    slug = model.license.slug if model.license else ""
    if slug not in _ACCEPTED:
        shown = (
            model.license.label if model.license else ""
        ) or "no Creative Commons licence"
        raise NotFree(
            f"Sketchfab model {model.uid} is under {shown!r}; only CC0, CC BY and "
            "CC BY-SA models are accepted (non-commercial ones wait for D-3)."
        )
    key, name = _ACCEPTED[slug]
    # The largest still of the model up to 1024 px wide is the poster
    posters = sorted(
        (t for t in model.thumbnails.images if 0 < t.width <= 1024),
        key=lambda t: t.width,
    )
    if not posters or not posters[-1].url.startswith("https://media.sketchfab.com/"):
        raise BadSource(f"Sketchfab model {model.uid} has no usable poster picture.")
    poster = posters[-1]
    page = model.viewerUrl or f"https://sketchfab.com/3d-models/{model.uid}"
    return SketchfabModel(
        uid=model.uid,
        title=" ".join(model.name.split()),
        description=" ".join(model.description.split())[:1000],
        author=model.user.displayName or "Unknown author",
        author_url=model.user.profileUrl,
        licence=key,
        licence_name=name,
        licence_url=(model.license.url if model.license else "").replace(
            "http://", "https://"
        ),
        page_url=page,
        poster_url=poster.url,
        poster_width=poster.width,
        poster_height=poster.height,
    )


def import_model(
    ref: str,
    fetcher: Fetcher,
    store: ImageStore,
    *,
    passages: list[str] | None = None,
) -> tuple[Image, bool]:
    """Import one model and attach it to `passages`; (picture, created).

    Like `import_from_url`: the picture is `pending` and each use `suggested`; a model
    already in the library only gets the new passages."""
    uid = parse_model_ref(ref)
    wanted = [parse_passage(text) for text in passages or []]
    books = {}
    for name, *_ in wanted:
        book = find_book(name)
        if book is None:
            raise BadSource(f"No book {name!r} in the library.")
        books[name] = book
    existing = Image.objects.filter(ref=f"{PREFIX}{uid}").first()
    created = existing is None
    if existing is None:
        model = parse_model(fetcher.get_json(api_url(uid)))
        poster = fetcher.get_bytes(model.poster_url)
        key = f"{KEY_PREFIX}sketchfab/{model.uid}.jpg"
        with transaction.atomic():
            image = Image.objects.create(
                ref=model.ref,
                cdn_key=model.ref,
                thumb_cdn_key=key,
                width=model.poster_width,
                height=model.poster_height,
                thumb_width=model.poster_width,
                thumb_height=model.poster_height,
                title_en=model.title,
                description=model.description,
                author=model.author,
                licence=model.licence,
                licence_name=model.licence_name,
                licence_url=model.licence_url,
                source_name="Sketchfab",
                source_url=model.page_url,
                file_url=model.poster_url,
                kind=Image.Kind.STILL_3D.value,
            )
            store.put(key, poster)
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
