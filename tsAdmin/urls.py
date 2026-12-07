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

from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.templatetags.static import static as static_url
from django.urls import include, path
from django.views.generic import RedirectView

from web import urls as web_urls
from web.views import accounts

urlpatterns = [
    path(
        "favicon.ico",
        RedirectView.as_view(url=static_url("web/brand/favicon.ico"), permanent=False),
        name="favicon",
    ),
    path("", include("tssite.urls")),
    path("", include("web.urls")),
    # The public pages, in English at their own address and in Hebrew under /he/
    # (spec 38). The language is the address, never a cookie or a header.
    *i18n_patterns(*web_urls.localized_patterns, prefix_default_language=False),
    # Sign in with Google. Not wrapped in static_page/db_page, so never cached;
    # web.middleware.AccountsMiddleware also sends no-store and gates the lot.
    path("accounts/", RedirectView.as_view(url="/accounts/today/")),
    path("accounts/profile/", accounts.profile, name="account_profile"),
    # The learner's own pages and endpoints (web/private_urls.py)
    path("accounts/", include("web.private_urls")),
    path("accounts/", include("allauth.urls")),
    path("admin/", admin.site.urls),
]

# Development only: serve the folder that stands in for the CDN bucket (pictures
# imported with LOCAL_CDN_ROOT set). `static()` returns nothing unless DEBUG is on.
if settings.LOCAL_CDN_ROOT:
    urlpatterns += static(
        f"{settings.LOCAL_CDN_URL}/", document_root=settings.LOCAL_CDN_ROOT
    )
