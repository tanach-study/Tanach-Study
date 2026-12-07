"""The private, per-learner pages and endpoints, all under /accounts/.

Included from tsAdmin/urls.py before allauth's URLs. None of these is wrapped in
static_page or db_page: they are different for every learner and must never be
cached (CloudFront does not cache /accounts/*, and AccountsMiddleware sends
no-store). Each feature adds its routes here.
"""

from django.urls import path

from .views import accounts, private

urlpatterns = [
    path("whoami/", private.whoami, name="whoami"),
    path("delete/", accounts.delete_account, name="account_delete"),
]
