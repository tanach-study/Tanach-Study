"""The content dump: which models go into it, and how it is written and uploaded.

The dump is for testing, so it holds the site's content only and never anything
about a person. `CONTENT_MODELS` is an allowlist: a model that is not listed is
not exported, and `tssite/test_content_export.py` fails when a model is in neither
`CONTENT_MODELS` nor `EXCLUDED_MODELS`, or when a listed model could carry a user.
"""

import datetime
import gzip
import os
import shutil
import tempfile
from pathlib import Path
from typing import Literal, Protocol

from django.core.management import call_command
from pydantic import BaseModel, ConfigDict, ValidationError

DEFAULT_BUCKET = "dev.tanachstudy.com"
DEFAULT_PREFIX = "db-dumps/"
LATEST_NAME = "latest.json.gz"

# Where the export records how it went, as `STATE_FILE` in this directory. The
# deploy mounts a host directory here; the Datadog Agent reads it (read-only) to
# report how old the last good dump is. Unset locally and in CI: nothing is written.
STATE_DIR_ENV = "CONTENT_EXPORT_STATE_DIR"
STATE_FILE = "state.json"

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
    "tssite.pereksummary",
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
    "tssite.schedule": "a learner's own schedule has an owner: user foreign key",
    "tssite.schedulepause": "belongs to a schedule, which may be a learner's",
    "tssite.scheduleitem": "what a learner put in their own schedule",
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


class ExportState(BaseModel):
    """How the last runs went; the Agent's check reads this file."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["success", "failure"]
    last_attempt: int
    # Epoch seconds of the last successful upload; None until there has been one
    last_success: int | None = None
    duration_seconds: int = 0
    bytes: int = 0


def read_state(directory: Path) -> ExportState | None:
    try:
        return ExportState.model_validate_json((directory / STATE_FILE).read_text())
    except (OSError, ValidationError):
        return None


def record_result(
    *, success: bool, started: float, finished: float, size: int = 0
) -> None:
    """Write the state file when `CONTENT_EXPORT_STATE_DIR` is set. Never raises: a
    full disk or a wrong mode must not turn a good export into a failed one."""
    directory = os.environ.get(STATE_DIR_ENV)
    if not directory:
        return
    folder = Path(directory)
    previous = read_state(folder)
    last_success = previous.last_success if previous else None
    if success:
        last_success = int(finished)
    state = ExportState(
        status="success" if success else "failure",
        last_attempt=int(finished),
        last_success=last_success,
        duration_seconds=int(finished - started),
        bytes=size,
    )
    try:
        tmp = folder / f"{STATE_FILE}.tmp"
        tmp.write_text(state.model_dump_json())
        tmp.chmod(0o644)
        tmp.replace(folder / STATE_FILE)
    except OSError as error:
        print(f"Could not record the export result in {folder}: {error}")
