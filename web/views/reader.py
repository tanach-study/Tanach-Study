"""The weekly Shabbat reader's settings (spec 68): /accounts/reader/ to choose
writers, topics and language and turn it on; and the email's one-click
unsubscribe, /accounts/reader/unsubscribe/<token>/. Both are 404 until
SHABBAT_READER_ENABLED is on (decision D-38)."""

import uuid

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from tssite.content.api import TOPIC_KEYS, TOPICS, ReaderSource, published_sources
from tssite.reminders.api import ReaderSubscription, can_email

from .common import Context
from .learner import render_learner
from .private import signed_in_user


def _on() -> None:
    if not settings.SHABBAT_READER_ENABLED:
        raise Http404


@login_required
@require_http_methods(["GET", "POST"])
def reader_settings(request: HttpRequest) -> HttpResponse:
    _on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    subscription, _ = ReaderSubscription.objects.get_or_create(user=user)
    sources = list(published_sources())
    if request.method == "POST":
        known = {source.id: source for source in sources}
        chosen = [
            known[int(value)]
            for value in request.POST.getlist("sources")
            if value.isdigit() and int(value) in known
        ]
        topics = [t for t in request.POST.getlist("topics") if t in TOPIC_KEYS]
        language = request.POST.get("language", "")
        if language not in ReaderSubscription.Language.values:
            language = ReaderSubscription.Language.BOTH
        subscription.enabled = request.POST.get("enabled") == "on"
        subscription.topics = topics
        subscription.language = language
        subscription.save(update_fields=["enabled", "topics", "language"])
        subscription.sources.set(chosen)
        return redirect("/accounts/reader/?saved=1")
    picked = set(subscription.sources.values_list("id", flat=True))
    context: Context = {
        "page_title": "Shabbat reader",
        "subscription": subscription,
        "email": user.email,
        "can_email": can_email(user),
        "sources": [
            {
                "source": source,
                "picked": source.id in picked,
                "sephardic": source.tradition == ReaderSource.Tradition.SEPHARDIC,
            }
            for source in sources
        ],
        "topics": [
            {"key": key, "label": label, "picked": key in (subscription.topics or [])}
            for key, label in TOPICS
        ],
        "languages": ReaderSubscription.Language.choices,
        "saved": request.GET.get("saved") == "1",
        "send_hour": settings.READER_SEND_HOUR,
    }
    return render_learner(request, "learner/reader.html", context, "today")


@csrf_exempt
@require_http_methods(["GET", "POST"])
def unsubscribe(request: HttpRequest, token: uuid.UUID) -> HttpResponse:
    """GET asks first (mail scanners open links); POST turns the reader off. No
    CSRF token: this is the RFC 8058 one-click unsubscribe, and all it can do is
    stop the email for whoever holds the link."""
    _on()
    subscription = (
        ReaderSubscription.objects.filter(unsubscribe_token=token)
        .select_related("user")
        .first()
    )
    if subscription is None:
        return render(
            request, "learner/reader_unsubscribe.html", {"unknown": True}, status=404
        )
    if request.method == "POST":
        if subscription.enabled:
            subscription.enabled = False
            subscription.save(update_fields=["enabled"])
        return render(request, "learner/reader_unsubscribe.html", {"done": True})
    return render(
        request,
        "learner/reader_unsubscribe.html",
        {"email": subscription.user.email, "enabled": subscription.enabled},
    )
