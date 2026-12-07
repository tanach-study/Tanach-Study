from django.conf import settings
from django.db.models.fields.files import FieldFile


def cdn_url(value: str | None) -> str:
    """Turn a stored file path into a full URL on the CDN.

    Uploaded files are stored as paths like "/archives/Torah/...mp3". Absolute
    URLs (which a storage backend with a custom domain would return) are left
    as they are.
    """
    if not value:
        return ""
    value = str(value)
    if value.startswith(("http://", "https://")):
        return value
    return f"{settings.CDN_BASE_URL}/{value.lstrip('/')}"


def file_url(field_file: FieldFile | None) -> str:
    """The CDN URL of a FileField's file, or "" if there is no file."""
    if not field_file:
        return ""
    return cdn_url(field_file.url)


def playable_url(field_file: FieldFile | None, external_url: str | None = None) -> str:
    """The address a player should load: the uploaded file's CDN URL, else the
    recording's own `audio_url`, else "" (nothing was recorded)."""
    return file_url(field_file) or cdn_url((external_url or "").strip())
