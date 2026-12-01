"""The account page. Sign-in itself is django-allauth's (see tsAdmin/urls.py)."""

from allauth.socialaccount.models import SocialAccount
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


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
