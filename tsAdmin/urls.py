"""tsAdmin URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/2.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from web import private_urls
from web.views import accounts

urlpatterns = [
    path("", include("tssite.urls")),
    path("", include("web.urls")),
    # Sign in with Google. Not wrapped in static_page/db_page, so never cached;
    # web.middleware.AccountsMiddleware also sends no-store and gates the lot.
    path("accounts/", RedirectView.as_view(url="/accounts/profile/")),
    path("accounts/profile/", accounts.profile, name="account_profile"),
    # Per-learner endpoints (web/private_urls.py), before allauth's catch-all
    path("accounts/", include(private_urls)),
    path("accounts/", include("allauth.urls")),
    path("admin/", admin.site.urls),
]
