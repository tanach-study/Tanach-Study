"""The transcript of a recording for the live player (spec 48): JSON for the
panel and WebVTT for captions. The same for everyone and cached; only a
published transcript is served (C-3), and only with TRANSCRIPT_PLAYER_ENABLED."""

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse

from tssite.transcripts.api import (
    TranscriptSegment,
    chapters_document,
    confirmed_markers,
    published_chapters,
    published_segments,
    recording_chapter,
    vtt,
)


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


def markers_json(request: HttpRequest, recording_id: int) -> HttpResponse:
    """GET /transcripts/<id>/markers.json: where the class reaches each pasuk,
    for "follow the pasuk" (spec 49). Confirmed markers only; {"chapter": the
    perek the recording is on, "markers": [[start_ms, chapter, verse], ...]}."""
    if not settings.PASUK_FOLLOW_ENABLED:
        raise Http404
    markers = confirmed_markers(recording_id)
    if not markers:
        raise Http404
    return JsonResponse(
        {
            "recording": recording_id,
            "chapter": recording_chapter(markers[0].recording),
            "markers": [[m.start_ms, m.chapter, m.verse] for m in markers],
        },
        json_dumps_params={"separators": (",", ":")},
    )


def chapters_json(request: HttpRequest, recording_id: int) -> HttpResponse:
    """GET /transcripts/<id>/chapters.json: the class's published chapters in the
    Podcasting 2.0 JSON chapters format (spec 49, for podcast:chapters)."""
    if not settings.PODCAST_CHAPTERS_ENABLED:
        raise Http404
    chapters = published_chapters(recording_id)
    if not chapters:
        raise Http404
    return JsonResponse(
        chapters_document(chapters),
        content_type="application/json+chapters",
        json_dumps_params={"ensure_ascii": False},
    )
