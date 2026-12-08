"""Car screens and smart speakers (spec 78).

GET  /accounts/car/browse/  the app's media browse tree for CarPlay and Android
                            Auto: Today (a review on Shabbat and yom tov),
                            Continue and My playlists (with PLAYLISTS_ENABLED).
                            Private JSON; 404 until CAR_ENABLED.
POST /hooks/alexa/          the Alexa skill (verified as Amazon requires; plays
                            the public שניים ליום, or a linked learner's own
                            Today with ALEXA_LINKING_ENABLED). 404 until
                            ALEXA_ENABLED.

Both wait on decision D-19 (the native app and its store accounts).
"""

import datetime
import logging
from collections.abc import Callable

import urllib3
from django.conf import settings
from django.contrib.auth.models import User
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from tssite.connector.api import READ_PROGRESS, grant_for, oauth_enabled
from tssite.reminders.api import (
    NotFromAlexa,
    Today,
    application_id,
    browse_tree,
    personal_schedule,
    public_schedule,
    respond,
    today_for,
    verify_request,
)
from tssite.schedules.api import local_today

from .learner import learner_settings
from .private import json_login_required

logger = logging.getLogger(__name__)
SPEAKER_TIMEZONE = "America/New_York"


@require_GET
@json_login_required
def car_browse(request: HttpRequest, user: User) -> HttpResponse:
    if not settings.CAR_ENABLED:
        raise Http404
    now = timezone.now()
    day = local_today(learner_settings(user).timezone, now)
    return JsonResponse(browse_tree(user, day, now))


def _now() -> datetime.datetime:
    return timezone.now()


def _fetch_cert(url: str) -> bytes:
    """Amazon's signing certificate chain (cached per URL in `verify_request`)."""
    response = urllib3.request("GET", url, timeout=urllib3.Timeout(connect=3, read=5))
    if response.status != 200:
        raise NotFromAlexa(f"certificate: HTTP {response.status}")
    return bytes(response.data)


def _public_today() -> Today:
    return today_for(public_schedule(), local_today(SPEAKER_TIMEZONE, _now()))


def _access_token(data: dict[str, object]) -> str:
    """context.System.user.accessToken: set by Alexa once the learner linked
    their account in the Alexa app (account linking)."""
    context = data.get("context")
    system = context.get("System") if isinstance(context, dict) else None
    user = system.get("user") if isinstance(system, dict) else None
    token = user.get("accessToken") if isinstance(user, dict) else None
    return token if isinstance(token, str) else ""


def _linked_user(data: dict[str, object]) -> User | None:
    """The learner a linked speaker speaks for: a live token from spec 76's
    OAuth with read:progress, for this endpoint. None when linking is off
    (ALEXA_LINKING_ENABLED, D-19; CONNECTOR_OAUTH_ENABLED, D-23), the speaker is
    not linked, or the token is expired or revoked (Alexa refreshes it)."""
    if not (settings.ALEXA_LINKING_ENABLED and oauth_enabled()):
        return None
    raw = _access_token(data)
    if not raw:
        return None
    resource = f"{settings.CONNECTOR_SITE_URL}/hooks/alexa"
    grant = grant_for(raw, resource, _now())
    if grant is None or READ_PROGRESS not in grant.scopes:
        return None
    return grant.user


def _today_for_speaker(data: dict[str, object]) -> Callable[[], Today]:
    """A linked learner's own schedule in their time zone; otherwise (or if they
    keep no personal schedule) the public שניים ליום in New York time."""
    user = _linked_user(data)
    if user is None:
        return _public_today
    schedule = personal_schedule(user)
    if schedule is None:
        return _public_today
    zone = learner_settings(user).timezone

    def mine() -> Today:
        return today_for(schedule, local_today(zone, _now()))

    return mine


@csrf_exempt
@never_cache
@require_POST
def alexa(request: HttpRequest) -> HttpResponse:
    """Infra: CloudFront must forward /hooks/* with POST, no caching and the
    Signature-256 and SignatureCertChainUrl headers (D-13)."""
    if not settings.ALEXA_ENABLED:
        raise Http404
    headers = {
        "SignatureCertChainUrl": request.headers.get("SignatureCertChainUrl", ""),
        "Signature-256": request.headers.get("Signature-256", ""),
    }
    try:
        data = verify_request(headers, request.body, _now(), _fetch_cert)
    except NotFromAlexa as error:
        logger.warning("Alexa request refused: %s", error)
        return HttpResponse("not verified", status=400)
    if not settings.ALEXA_SKILL_ID or application_id(data) != settings.ALEXA_SKILL_ID:
        return HttpResponse("wrong skill", status=400)
    answer = respond(data, _today_for_speaker(data))
    return JsonResponse(
        answer if answer is not None else {"version": "1.0", "response": {}}
    )
