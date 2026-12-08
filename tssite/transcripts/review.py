"""Reviewing a transcript (spec 47, second half): who may edit and publish,
what saving the lines checks, and what publishing does.

- Any active staff member may correct a machine draft or one in review.
  Saving moves a machine draft to `in_review`, so the pipeline never writes
  over a person's corrections (`pipeline.store` skips anything past `machine`).
- Publishing makes the transcript public (player, search, captions and feeds).
  Only a member of the "Transcript reviewers" group, or a superuser, may
  publish, unpublish or edit a published transcript. Decision C-3 is who is in
  that group; until it is made the group is empty and only superusers can.
- The editor sends every line back at once; `save_lines` checks them and
  replaces the lines in one transaction. `version` (the transcript's
  `updated_at`) stops two people from overwriting each other's work.
"""

import re

from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, QuerySet
from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from tssite.transcripts.models import Transcript, TranscriptSegment, TranscriptStatus
from tssite.transcripts.text import language_of, search_form

REVIEWERS_GROUP = "Transcript reviewers"
MAX_LINES = 5000
_VERSE_REF = re.compile(r"\d{1,3}:\d{1,3}(-\d{1,3}(:\d{1,3})?)?")


class NotAllowed(PermissionDenied):
    """The user may not do this to this transcript."""


class ReviewError(ValueError):
    """The lines sent back cannot be saved as they are."""


class Conflict(ReviewError):
    """Someone else saved the transcript after this editor opened it."""


class LineEdit(BaseModel):
    """One line as the review screen sends it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    start_ms: int = Field(ge=0, le=24 * 3600 * 1000)
    end_ms: int = Field(ge=0, le=24 * 3600 * 1000)
    text: str = Field(max_length=4000)
    speaker: str = Field(default="", max_length=100)
    verse_ref: str = Field(default="", max_length=32)


_LINES = TypeAdapter(list[LineEdit])


def ensure_reviewers_group() -> Group:
    group, _ = Group.objects.get_or_create(name=REVIEWERS_GROUP)
    return group


def is_staff(user: User | None) -> bool:
    return user is not None and user.is_active and user.is_staff


def can_publish(user: User | None) -> bool:
    if user is None or not is_staff(user):
        return False
    return user.is_superuser or user.groups.filter(name=REVIEWERS_GROUP).exists()


def can_edit(user: User | None, transcript: Transcript) -> bool:
    if not is_staff(user):
        return False
    if transcript.status == TranscriptStatus.PUBLISHED:
        return can_publish(user)
    return True


def version(transcript: Transcript) -> str:
    return transcript.updated_at.isoformat()


def parse_lines(raw: object) -> list[LineEdit]:
    """The lines from the editor's JSON, checked: each has text, ends after it
    starts, and starts no earlier than the line before it."""
    try:
        lines = _LINES.validate_python(raw)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise ReviewError(f"line data: {where}: {first['msg']}") from error
    if not lines:
        raise ReviewError("a transcript needs at least one line")
    if len(lines) > MAX_LINES:
        raise ReviewError(f"more than {MAX_LINES} lines")
    cleaned: list[LineEdit] = []
    previous = -1
    for n, line in enumerate(lines, 1):
        text = " ".join(line.text.split())
        if not text:
            raise ReviewError(f"line {n} is empty (delete it or merge it)")
        if line.end_ms <= line.start_ms:
            raise ReviewError(f"line {n} ends before it starts")
        if line.start_ms < previous:
            raise ReviewError(f"line {n} starts before line {n - 1}")
        ref = line.verse_ref.strip()
        if ref and not _VERSE_REF.fullmatch(ref):
            raise ReviewError(f'line {n}: pasuk "{ref}" is not like 6:11 or 6:11-12')
        previous = line.start_ms
        cleaned.append(
            LineEdit(
                start_ms=line.start_ms,
                end_ms=line.end_ms,
                text=text,
                speaker=" ".join(line.speaker.split()),
                verse_ref=ref,
            )
        )
    return cleaned


@transaction.atomic
def save_lines(
    transcript: Transcript, lines: list[LineEdit], user: User, seen_version: str
) -> Transcript:
    """Replace the transcript's lines with the reviewer's. A machine draft
    becomes `in_review`; a published one stays published (a correction)."""
    locked = Transcript.objects.select_for_update().get(pk=transcript.pk)
    if not can_edit(user, locked):
        raise NotAllowed(
            "Only a transcript reviewer can change a published transcript (C-3)."
        )
    if seen_version and seen_version != version(locked):
        raise Conflict(
            "Someone saved this transcript after you opened it. Reload to see "
            "their changes."
        )
    locked.segments.all().delete()
    rows = [
        TranscriptSegment(
            transcript=locked,
            index=i,
            start_ms=line.start_ms,
            end_ms=line.end_ms,
            text=line.text,
            language=language_of(line.text),
            speaker=line.speaker,
            verse_ref=line.verse_ref,
            search_text=search_form(line.text),
        )
        for i, line in enumerate(lines)
    ]
    TranscriptSegment.objects.bulk_create(rows, batch_size=500)
    found = {r.language for r in rows}
    locked.language_mix = "+".join(
        lang for lang in ("en", "he") if lang in found or "mixed" in found
    )
    if locked.status == TranscriptStatus.MACHINE:
        locked.status = TranscriptStatus.IN_REVIEW
    locked.save(update_fields=["language_mix", "status", "updated_at"])
    return locked


@transaction.atomic
def publish(transcript: Transcript, user: User) -> Transcript:
    """Make the transcript public and record who checked it."""
    if not can_publish(user):
        raise NotAllowed("Only a transcript reviewer can publish (C-3).")
    if not transcript.segments.exists():
        raise ReviewError("a transcript with no lines cannot be published")
    transcript.status = TranscriptStatus.PUBLISHED
    transcript.reviewed_by = user
    transcript.reviewed_at = timezone.now()
    transcript.save(
        update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"]
    )
    return transcript


@transaction.atomic
def unpublish(transcript: Transcript, user: User) -> Transcript:
    """Hide a published transcript again (back to `in_review`)."""
    if not can_publish(user):
        raise NotAllowed("Only a transcript reviewer can unpublish (C-3).")
    transcript.status = TranscriptStatus.IN_REVIEW
    transcript.reviewed_by = None
    transcript.reviewed_at = None
    transcript.save(
        update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"]
    )
    return transcript


def review_queue(status: str = "", sefer: str = "") -> QuerySet[Transcript]:
    """Transcripts for the review list, the ones waiting longest first."""
    queryset = Transcript.objects.select_related(
        "recording__part__unit__book", "recording__teacher", "reviewed_by"
    )
    if status:
        queryset = queryset.filter(status=status)
    if sefer:
        queryset = queryset.filter(recording__part__unit__book__slug=sefer)
    return queryset.order_by(
        "status", "recording__part__unit__book__slug", "recording_id"
    )


def transcript_for_review(recording_id: int) -> Transcript | None:
    return (
        Transcript.objects.select_related(
            "recording__part__unit__book", "recording__teacher", "reviewed_by"
        )
        .filter(recording_id=recording_id)
        .first()
    )


def line_counts(transcript_ids: list[int]) -> dict[int, int]:
    """How many lines each of these transcripts has."""
    rows = (
        TranscriptSegment.objects.filter(transcript_id__in=transcript_ids)
        .values_list("transcript_id")
        .annotate(n=Count("id"))
        .values_list("transcript_id", "n")
    )
    return dict(rows)
