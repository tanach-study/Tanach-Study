"""What the public may see of a transcript: only a published one (C-3)."""

from tssite.transcripts.models import Transcript, TranscriptSegment, TranscriptStatus
from tssite.transcripts.text import vtt_time


def published_transcript(recording_id: int) -> Transcript | None:
    return (
        Transcript.objects.filter(
            recording_id=recording_id, status=TranscriptStatus.PUBLISHED
        )
        .select_related("recording")
        .first()
    )


def published_segments(recording_id: int) -> list[TranscriptSegment] | None:
    """The lines of the recording's published transcript, in order, or None
    when it has none (or it is still a draft)."""
    transcript = published_transcript(recording_id)
    if transcript is None:
        return None
    return list(transcript.segments.order_by("index"))


def has_published_transcript(recording_id: int) -> bool:
    return Transcript.objects.filter(
        recording_id=recording_id, status=TranscriptStatus.PUBLISHED
    ).exists()


def published_transcript_recordings(recording_ids: list[int]) -> set[int]:
    """Which of these recordings have a published transcript (one query)."""
    return set(
        Transcript.objects.filter(
            recording_id__in=recording_ids, status=TranscriptStatus.PUBLISHED
        ).values_list("recording_id", flat=True)
    )


def published_transcripts() -> list[Transcript]:
    """Every published transcript, by recording (for Ask's index)."""
    return list(
        Transcript.objects.filter(status=TranscriptStatus.PUBLISHED).order_by(
            "recording_id"
        )
    )


def vtt(segments: list[TranscriptSegment]) -> str:
    """WebVTT captions (S10): one cue per line, numbered from 1."""
    cues = ["WEBVTT", ""]
    for n, segment in enumerate(segments, 1):
        end = max(segment.end_ms, segment.start_ms + 1)
        text = " ".join(segment.text.replace("-->", "→").split())
        cues += [str(n), f"{vtt_time(segment.start_ms)} --> {vtt_time(end)}", text, ""]
    return "\n".join(cues)
