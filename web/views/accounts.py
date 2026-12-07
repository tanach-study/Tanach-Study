"""The account page, and deleting an account. Sign-in itself is django-allauth's
(see tsAdmin/urls.py)."""

from allauth.socialaccount.models import SocialAccount
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .private import signed_in_user


@login_required
def profile(request: HttpRequest) -> HttpResponse:
    user = request.user
    if not user.is_authenticated:
        raise PermissionDenied
    account = SocialAccount.objects.filter(user=user).first()
    return render(
        request,
        "accounts/profile.html",
        {
            "name": user.get_full_name() or user.get_username(),
            "email": user.email,
            "avatar_url": account.get_avatar_url() if account else None,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def delete_account(request: HttpRequest) -> HttpResponse:
    """Delete the account and everything stored about the learner.

    Their progress, learning days, settings and own schedules (with their
    pauses) go with it (all CASCADE). Staff accounts are managed in /admin/ and
    cannot delete themselves here.
    """
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    if user.is_staff or user.is_superuser:
        return render(request, "accounts/delete.html", {"staff": True}, status=403)
    if request.method == "POST":
        with transaction.atomic():
            logout(request)
            user.delete()
        return redirect("/?account=deleted")
    return render(request, "accounts/delete.html", {"staff": False})
