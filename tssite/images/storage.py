"""Where picture files go: the CDN bucket in production, a folder in development.

In production the files are written through Django's default storage (the S3
bucket behind cdn.tanachstudy.com) under `assets/images/`, and pages link to
them with absolute CDN URLs, like the audio. In development (`LOCAL_CDN_ROOT`
set, DEBUG or CI only) they are written to a folder that the development server
serves at `LOCAL_CDN_URL`.
"""

from pathlib import Path
from typing import Protocol

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from tssite.core.files import cdn_url

KEY_PREFIX = "assets/images/"


class ImageStore(Protocol):
    def exists(self, key: str) -> bool: ...

    def put(self, key: str, data: bytes) -> None: ...


class LocalStore:
    """Files under a folder (development and tests)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError(f"Key escapes the storage folder: {key}")
        return path

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class DjangoStorageStore:
    """Files in Django's default storage (the CDN bucket in production)."""

    def exists(self, key: str) -> bool:
        return default_storage.exists(key)

    def put(self, key: str, data: bytes) -> None:
        if default_storage.exists(key):
            default_storage.delete(key)
        default_storage.save(key, ContentFile(data))


def default_store() -> ImageStore:
    root = settings.LOCAL_CDN_ROOT
    if root:
        return LocalStore(Path(root))
    return DjangoStorageStore()


def image_url(key: str) -> str:
    """The URL a page uses for the file at `key`."""
    if not key:
        return ""
    if settings.LOCAL_CDN_ROOT:
        return f"{settings.LOCAL_CDN_URL}/{key.lstrip('/')}"
    return cdn_url(key)
