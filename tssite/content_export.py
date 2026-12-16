"""The content dump: which models go into it, and how it is written and uploaded.

The dump is for testing, so it holds the site's content only and never anything
about a person. `CONTENT_MODELS` is an allowlist: a model that is not listed is
not exported, and `tssite/test_content_export.py` fails when a model is in neither
`CONTENT_MODELS` nor `EXCLUDED_MODELS`, or when a listed model could carry a user.
"""

import datetime
import gzip
import shutil
import tempfile
from pathlib import Path
from typing import Protocol

from django.core.management import call_command

DEFAULT_BUCKET = "dev.tanachstudy.com"
DEFAULT_PREFIX = "db-dumps/"
LATEST_NAME = "latest.json.gz"

# Everything the public pages and the admin's content screens read. Loaded with
# `manage.py loaddata`, in this order (parents first; dumpdata sorts by
# dependency anyway). Plain primary keys: none of these refers to a model outside
# the list, so the dump loads into an empty database without natural keys.
CONTENT_MODELS: tuple[str, ...] = (
    "tssite.sponsor",
    "tssite.corpus",
    "tssite.bookgroup",
    "tssite.book",
    "tssite.unit",
    "tssite.part",
    "tssite.series",
    "tssite.teacher",
    "tssite.recording",
    "tssite.teamimreading",
    "tssite.schedule",
    "tssite.schedulepause",
)

# Every other model, with why it stays out. Err on exclusion: add a model here
# unless it is plainly content.
EXCLUDED_MODELS: dict[str, str] = {
    "auth.user": "accounts: names, emails, password hashes",
    "auth.group": "access control",
    "auth.permission": "access control; rebuilt by migrate",
    "contenttypes.contenttype": "rebuilt by migrate; ids differ between databases",
    "sessions.session": "login sessions",
    "admin.logentry": "refers to users and holds what staff changed",
    "sites.site": "not installed; listed in case it is",
    "account.emailaddress": "email addresses (allauth)",
    "account.emailconfirmation": "email addresses (allauth)",
    "socialaccount.socialaccount": "Google identity of a user (allauth)",
    "socialaccount.socialapp": "OAuth client id and secret (allauth)",
    "socialaccount.socialtoken": "OAuth tokens (allauth)",
    "tssite.unitcompletion": "what a user learned: user foreign key",
    "tssite.recordingposition": "where a user stopped playing: user foreign key",
    "tssite.learningday": "a user's learning days: user foreign key",
}


class S3Client(Protocol):
    """The one S3 call the export makes (boto3 ships no types)."""

    def upload_file(
        self, Filename: str, Bucket: str, Key: str, ExtraArgs: dict[str, str]
    ) -> None: ...


def dump_name(today: datetime.date) -> str:
    return f"tanach-study-content-{today.isoformat()}.json.gz"


def write_dump(path: Path) -> int:
    """Write the gzipped JSON fixture of `CONTENT_MODELS` to `path`; return its size."""
    with tempfile.TemporaryFile("w+b") as raw:
        with open(raw.fileno(), "w", encoding="utf-8", closefd=False) as out:
            call_command("dumpdata", *CONTENT_MODELS, indent=None, stdout=out)
        raw.seek(0)
        with (
            path.open("wb") as target,
            gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as zipped,
        ):
            shutil.copyfileobj(raw, zipped)
    return path.stat().st_size


def upload_dump(
    client: S3Client, path: Path, bucket: str, prefix: str, today: datetime.date
) -> list[str]:
    """Put the dump at `<prefix><dated name>` and `<prefix>latest.json.gz`."""
    prefix = prefix if prefix.endswith("/") else prefix + "/"
    keys = [prefix + dump_name(today), prefix + LATEST_NAME]
    for key in keys:
        client.upload_file(
            str(path),
            bucket,
            key,
            {"ServerSideEncryption": "AES256", "ContentType": "application/gzip"},
        )
    return keys
