"""Reading practice (spec 74), under /accounts/ (private, never cached).

GET  /accounts/practice/<sefer>/<perek>/  the pesukim, the טעמים readings
                                          (Sephardic first) and the recorder
POST /accounts/practice/attempt/          one recording (size-limited): the
                                          score and feedback as JSON

404 while READING_PRACTICE_ENABLED is off (decision D-20). The browser asks for
the microphone only after a tap, and only if CloudFront's Permissions-Policy
allows microphone=(self) on /accounts/practice/* (O-12, Joey).
"""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from tssite.progress.api import (
    AUDIO_TYPES,
    AttemptInput,
    PracticeAudioStore,
    ReadingAttempt,
    Scorer,
    ScorerUnavailable,
    award_badges,
    default_practice_store,
    default_scorer,
    practice_attempts_today,
    practice_book,
    record_attempt,
    references,
)

from .common import Context
from .learner import render_learner
from .private import json_login_required, signed_in_user


def _scorer() -> Scorer:
    return default_scorer()


def _store() -> PracticeAudioStore | None:
    return default_practice_store()


def _on() -> None:
    if not settings.READING_PRACTICE_ENABLED:
        raise Http404


@login_required
@require_GET
def page(request: HttpRequest, sefer: str, perek: int) -> HttpResponse:
    _on()
    user = signed_in_user(request)
    found = practice_book(sefer, perek)
    if user is None or found is None:
        raise Http404
    book, verses = found
    try:
        _scorer()
        ready = True
    except ScorerUnavailable:
        ready = False
    context: Context = {
        "book": book,
        "perek": perek,
        "verses": [{"number": n, "text": t} for n, t in enumerate(verses, start=1)],
        "readings": references(sefer, perek),
        "scorer_ready": ready,
        "challenge_enabled": settings.CHALLENGE_ENABLED,
        "max_bytes": settings.PRACTICE_MAX_UPLOAD_BYTES,
        "keeps_audio": bool(settings.PRACTICE_AUDIO_BUCKET),
        "audio_days": settings.PRACTICE_AUDIO_DAYS,
        "attempts": ReadingAttempt.objects.filter(
            user=user, book__slug=sefer, chapter=perek
        )[:5],
    }
    return render_learner(request, "accounts/practice.html", context, "me")


def _int(value: str | None) -> int | None:
    return int(value) if value and value.isdigit() else None


@require_POST
@json_login_required
def attempt(request: HttpRequest, user: User) -> HttpResponse:
    _on()
    upload = request.FILES.get("audio")
    if upload is None or not upload.size:
        return JsonResponse({"error": "no recording"}, status=400)
    if upload.size > settings.PRACTICE_MAX_UPLOAD_BYTES:
        return JsonResponse({"error": "That recording is too long."}, status=413)
    content_type = (upload.content_type or "").split(";", 1)[0].strip().lower()
    if content_type not in AUDIO_TYPES:
        return JsonResponse({"error": "not an audio recording"}, status=415)
    if practice_attempts_today(user) >= settings.PRACTICE_DAILY_LIMIT:
        return JsonResponse(
            {"error": "That's a lot of practice for one day! Try again tomorrow."},
            status=429,
        )
    perek = _int(request.POST.get("perek"))
    start = _int(request.POST.get("verse_start"))
    end = _int(request.POST.get("verse_end")) or start
    if perek is None or start is None or end is None:
        return JsonResponse({"error": "which pesukim?"}, status=400)
    try:
        scorer = _scorer()
        saved, result = record_attempt(
            AttemptInput(
                user=user,
                sefer=request.POST.get("sefer", ""),
                perek=perek,
                verse_start=start,
                verse_end=end,
                reference=request.POST.get("reference", "sephardi"),
                audio=upload.read(),
                content_type=content_type,
            ),
            scorer,
            _store(),
        )
    except ScorerUnavailable:
        return JsonResponse(
            {"error": "Scoring isn't ready yet. Your recording was not kept."},
            status=503,
        )
    except ValueError:
        return JsonResponse({"error": "which pesukim?"}, status=400)
    badges = award_badges(user) if settings.CHALLENGE_ENABLED else []
    return JsonResponse(
        {"id": saved.pk, "score": result.score, **result.feedback(), "badges": badges}
    )
