"""'Take the challenge' (spec 74), under /accounts/ (private, never cached).

GET /accounts/challenge/  levels with progress, badges, and each of the
                          learner's groups' practice this week (ranked only
                          where the group opted in to a leaderboard)

404 while CHALLENGE_ENABLED is off (decision D-20)."""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from tssite.progress.api import (
    BADGES,
    badges_of,
    group_challenge,
    groups_of,
    levels_for,
)
from tssite.schedules.api import local_today

from .common import Context
from .learner import learner_settings, render_learner
from .private import signed_in_user


@login_required
@require_GET
def page(request: HttpRequest) -> HttpResponse:
    if not settings.CHALLENGE_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        raise Http404
    today = local_today(learner_settings(user).timezone, timezone.now())
    earned = badges_of(user)
    have = {b.slug for b in earned}
    context: Context = {
        "levels": levels_for(user),
        "earned": earned,
        "to_earn": [rule for rule in BADGES if rule.slug not in have],
        "groups": [group_challenge(g, user, today) for g in groups_of(user)]
        if settings.GROUPS_ENABLED
        else [],
    }
    return render_learner(request, "accounts/challenge.html", context, "me")
