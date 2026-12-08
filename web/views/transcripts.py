"""The transcript of a recording for the live player (spec 48): JSON for the
panel and WebVTT for captions. The same for everyone and cached; only a
published transcript is served (C-3), and only with TRANSCRIPT_PLAYER_ENABLED."""

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse

from tssite.transcripts.api import TranscriptSegment, published_segments, vtt


def _lines(recording_id: int) -> list[TranscriptSegment]:
    if not settings.TRANSCRIPT_PLAYER_ENABLED:
        raise Http404
    segments = published_segments(recording_id)
    if not segments:
        raise Http404
    return segments


def segments_json(request: HttpRequest, recording_id: int) -> HttpResponse:
    """GET /transcripts/<id>.json: {"recording": id, "lines": [[start_ms, end_ms,
    text, language, speaker], ...]} in order."""
    lines = _lines(recording_id)
    return JsonResponse(
        {
            "recording": recording_id,
            "lines": [
                [s.start_ms, s.end_ms, s.text, s.language, s.speaker] for s in lines
            ],
        },
        json_dumps_params={"ensure_ascii": False, "separators": (",", ":")},
    )


def segments_vtt(request: HttpRequest, recording_id: int) -> HttpResponse:
    """GET /transcripts/<id>.vtt: captions (S10)."""
    return HttpResponse(
        vtt(_lines(recording_id)), content_type="text/vtt; charset=utf-8"
    )
