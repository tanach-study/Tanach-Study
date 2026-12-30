"""The private, per-learner pages and endpoints, all under /accounts/.

Included from tsAdmin/urls.py before allauth's URLs. None of these is wrapped in
static_page or db_page: they are different for every learner and must never be
cached (CloudFront does not cache /accounts/*, and AccountsMiddleware sends
no-store). Each feature adds its routes here.
"""

from django.urls import path

from .views import private, progress, today, tracks

urlpatterns = [
    path("whoami/", private.whoami, name="whoami"),
    # Mark a perek learned (web/static/web/js/learned.js)
    # Today (web/views/today.py) and where the player reports how far it got
    path("today/", today.today, name="account_today"),
    path("position/", today.position, name="account_position"),
    path("progress/", progress.progress, name="progress"),
    path("progress/learned/", progress.learned, name="progress_learned"),
    path("progress/learned/undo/", progress.learned_undo, name="progress_undo"),
    # Own-pace tracks (web/views/tracks.py)
    path("tracks/", tracks.tracks, name="account_tracks"),
    path("tracks/new/", tracks.new_track, name="account_track_new"),
    path(
        "tracks/<int:track_id>/learned/",
        tracks.track_learned,
        name="account_track_learned",
    ),
    path("tracks/<int:track_id>/stop/", tracks.track_stop, name="account_track_stop"),
]
