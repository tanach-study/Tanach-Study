"""The account page. Sign-in itself is django-allauth's (see tsAdmin/urls.py)."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def profile(request):
    account = request.user.socialaccount_set.first()
    return render(
        request,
        "accounts/profile.html",
        {
            "name": request.user.get_full_name() or request.user.get_username(),
            "email": request.user.email,
            "avatar_url": account.get_avatar_url() if account else None,
        },
    )
