"""The private, per-learner pages and endpoints, all under /accounts/.

Included from tsAdmin/urls.py before allauth's URLs. None of these is wrapped in
static_page or db_page: they are different for every learner and must never be
cached (CloudFront does not cache /accounts/*, and AccountsMiddleware sends
no-store). Each feature adds its routes here.
"""

from django.urls import path

from .views import (
    accounts,
    ask,
    follows,
    me,
    my_schedule,
    oauth,
    playlists,
    notes,
    private,
    progress,
    quizzes,
    reminders,
    review,
    schedule_tools,
    teamim,
    today,
    whatsapp,
)
from .views import (
    print as print_views,
)

urlpatterns = [
    path("whoami/", private.whoami, name="whoami"),
    # The AI apps connected to my account, and disconnecting them (spec 76)
    path("connections/", oauth.connections, name="connections"),
    # Playlists, my own podcast (spec 58)
    path("playlists/", playlists.index, name="playlists"),
    path("playlists/<int:playlist_id>/", playlists.detail, name="playlist"),
    path(
        "playlists/<int:playlist_id>/reorder/",
        playlists.reorder_items,
        name="playlist_reorder",
    ),
    # Ask a teacher (spec 52, S24): send my unanswered question to the teachers
    path("ask/teacher/", ask.ask_teacher, name="ask_teacher"),
    path("delete/", accounts.delete_account, name="account_delete"),
    # Resume where you stopped, and mark learned (web/static/web/js/progress.js)
    path("progress/", progress.progress, name="progress"),
    path("progress/position/", progress.position, name="progress_position"),
    path("progress/learned/", progress.learned, name="progress_learned"),
    path("progress/learned/undo/", progress.learned_undo, name="progress_undo"),
    # How the learner likes the text of a perek (spec 36)
    path("preferences/", progress.preferences, name="preferences"),
    # Where the learner stopped in the continuous טעמים reading (spec 35)
    path("teamim/state/", teamim.state, name="teamim_state"),
    # Where a learner lands after signing in
    path("today/", today.today, name="today"),
    # Streak, totals and the map of what they have learned
    path("me/", me.me, name="my_learning"),
    # The daily email
    path("reminders/", reminders.reminder_settings, name="reminders"),
    path(
        "reminders/unsubscribe/<uuid:token>/",
        reminders.unsubscribe,
        name="reminders_unsubscribe",
    ),
    # The week's printable packet for the schedules the learner keeps (spec 23)
    path("print/week/", print_views.my_week, name="my_print_week"),
    # The learner's notes and highlights on the text (spec 56; NOTES_ENABLED)
    path("notes/", notes.notes, name="notes"),
    path("notes/<int:note_id>/delete/", notes.note_delete, name="note_delete"),
    path("notes/highlights/", notes.highlight, name="highlights"),
    path(
        "notes/highlights/<int:highlight_id>/delete/",
        notes.highlight_delete,
        name="highlight_delete",
    ),
    path("notes/all/", notes.all_notes_page, name="notes_all"),
    path(
        "print/notes/<slug:sefer>/<str:perek>/",
        print_views.my_notes,
        name="print_my_notes",
    ),
    # Review a week and a month after learning (spec 62; REVIEW_ENABLED)
    path("review/", review.review_page, name="review"),
    path("review/<int:unit_id>/", review.review_answer, name="review_answer"),
    # A signed-in learner's quiz answers (spec 63; QUIZZES_ENABLED)
    path("quizzes/attempt/", quizzes.attempt, name="quiz_attempt"),
    # WhatsApp: link a number with a code, set the time, switch off (spec 22)
    path("reminders/whatsapp/", whatsapp.start, name="whatsapp_start"),
    path("reminders/whatsapp/verify/", whatsapp.verify, name="whatsapp_verify"),
    path("reminders/whatsapp/settings/", whatsapp.update, name="whatsapp_settings"),
    # The learner's own schedule
    path("schedule/", my_schedule.schedule_home, name="my_schedule"),
    path("schedule/new/", my_schedule.schedule_new, name="my_schedule_new"),
    path(
        "schedule/<uuid:schedule_id>/media/",
        my_schedule.schedule_media,
        name="my_schedule_media",
    ),
    # Pause it, add it to a calendar, catch up (spec 24)
    path(
        "schedule/<uuid:schedule_id>/pauses/",
        schedule_tools.pause_add,
        name="schedule_pause_add",
    ),
    path(
        "schedule/<uuid:schedule_id>/pauses/<uuid:pause_id>/delete/",
        schedule_tools.pause_delete,
        name="schedule_pause_delete",
    ),
    path(
        "schedule/<uuid:schedule_id>/calendar/",
        schedule_tools.calendar_feed,
        name="schedule_calendar",
    ),
    path(
        "schedule/<uuid:schedule_id>/catch-up/shift/",
        schedule_tools.catch_up_shift,
        name="schedule_catch_up_shift",
    ),
    path("schedule/preview/", my_schedule.schedule_preview, name="my_schedule_preview"),
    # Following a featured schedule (web/static/web/js/follow.js)
    path("schedules/following/", follows.following, name="schedules_following"),
    path(
        "schedules/<uuid:schedule_id>/follow/",
        follows.follow_schedule,
        name="schedule_follow",
    ),
    path(
        "schedules/<uuid:schedule_id>/unfollow/",
        follows.unfollow_schedule,
        name="schedule_unfollow",
    ),
]
