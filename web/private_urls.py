"""The private, per-learner pages and endpoints, all under /accounts/.

Included from tsAdmin/urls.py before allauth's URLs. None of these is wrapped in
static_page or db_page: they are different for every learner and must never be
cached (CloudFront does not cache /accounts/*, and AccountsMiddleware sends
no-store). Each feature adds its routes here.
"""

from django.urls import path

from .views import my_schedules, private, progress, today

urlpatterns = [
    path("whoami/", private.whoami, name="whoami"),
    # Mark a perek learned (web/static/web/js/learned.js)
    # Today (web/views/today.py) and where the player reports how far it got
    path("today/", today.today, name="account_today"),
    path("position/", today.position, name="account_position"),
    path("progress/", progress.progress, name="progress"),
    # A learner's own schedules (web/views/my_schedules.py)
    path("schedules/", my_schedules.schedule_list, name="my_schedules"),
    path("schedules/add/", my_schedules.add, name="my_schedules_add"),
    path(
        "schedules/<uuid:schedule_id>/",
        my_schedules.schedule_detail,
        name="my_schedule",
    ),
    path("progress/learned/", progress.learned, name="progress_learned"),
    path("progress/learned/undo/", progress.learned_undo, name="progress_undo"),
]
