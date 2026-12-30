"""The private, per-learner pages and endpoints, all under /accounts/.

Included from tsAdmin/urls.py before allauth's URLs. None of these is wrapped in
static_page or db_page: they are different for every learner and must never be
cached (CloudFront does not cache /accounts/*, and AccountsMiddleware sends
no-store). Each feature adds its routes here.
"""

from django.urls import path

from .views import mishna_year, private, progress, today

urlpatterns = [
    path("whoami/", private.whoami, name="whoami"),
    # Mark a perek learned (web/static/web/js/learned.js)
    # Today (web/views/today.py) and where the player reports how far it got
    path("today/", today.today, name="account_today"),
    # Mishna in a year: start, change or stop the learner's plan
    path("mishna-year/", mishna_year.mishna_year, name="account_mishna_year"),
    path("position/", today.position, name="account_position"),
    path("progress/", progress.progress, name="progress"),
    path("progress/learned/", progress.learned, name="progress_learned"),
    path("progress/learned/undo/", progress.learned_undo, name="progress_undo"),
]
