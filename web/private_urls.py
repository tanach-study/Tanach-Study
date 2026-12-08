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
    dedications,
    challenge,
    devices,
    follows,
    groups,
    me,
    my_schedule,
    oauth,
    playlists,
    notes,
    practice,
    private,
    progress,
    quizzes,
    reader,
    reminders,
    review,
    schedule_tools,
    siyum,
    sms,
    teamim,
    telegram,
    today,
    voice,
    whatsapp,
    year,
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
    # Siyum certificates and the weekly goal (spec 71; off until D-21)
    path("siyum/", siyum.siyum_list, name="siyum_list"),
    path("siyum/<int:siyum_id>/", siyum.certificate, name="siyum_certificate"),
    path("goals/", siyum.goals, name="weekly_goals"),
    # The app and push reminders (spec 70; off until D-19)
    path("devices/", devices.register, name="devices"),
    path("devices/remove/", devices.remove, name="devices_remove"),
    path("push/latest/", devices.latest, name="push_latest"),
    # Learning together (spec 72; off until D-21)
    path("groups/", groups.group_list, name="groups"),
    path("groups/new/", groups.group_new, name="group_new"),
    path("groups/join/<uuid:token>/", groups.group_join, name="group_join"),
    path("groups/<uuid:group_id>/", groups.group_detail, name="group_detail"),
    path("groups/<uuid:group_id>/leave/", groups.group_leave, name="group_leave"),
    path("groups/<uuid:group_id>/hide/", groups.group_hide, name="group_hide"),
    path("groups/<uuid:group_id>/invite/", groups.group_invite, name="group_invite"),
    path("groups/<uuid:group_id>/goal/", groups.group_goal, name="group_goal"),
    path(
        "groups/<uuid:group_id>/leaderboard/",
        groups.group_leaderboard,
        name="group_leaderboard",
    ),
    path("groups/<uuid:group_id>/children/", groups.child_add, name="child_add"),
    path(
        "groups/<uuid:group_id>/children/<int:child_id>/learned/",
        groups.child_learned,
        name="child_learned",
    ),
    path(
        "groups/<uuid:group_id>/children/<int:child_id>/remove/",
        groups.child_remove,
        name="child_remove",
    ),
    path(
        "groups/<uuid:group_id>/remove/<int:member_id>/",
        groups.group_remove,
        name="group_remove",
    ),
    # The daily email
    path("reminders/", reminders.reminder_settings, name="reminders"),
    path(
        "reminders/unsubscribe/<uuid:token>/",
        reminders.unsubscribe,
        name="reminders_unsubscribe",
    ),
    # The weekly Shabbat reader (spec 68; off until D-38)
    path("reader/", reader.reader_settings, name="reader_settings"),
    path(
        "reader/unsubscribe/<uuid:token>/",
        reader.unsubscribe,
        name="reader_unsubscribe",
    ),
    # Your year in Tanach (spec 80, S28; off until switched on)
    path("year/<int:year>/", year.year_page, name="year_in_tanach"),
    path("year/<int:year>/card.svg", year.year_card, name="year_in_tanach_card"),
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
    # SMS: link a number with a code, set the time, switch off (spec 75)
    path("reminders/sms/", sms.start, name="sms_start"),
    path("reminders/sms/verify/", sms.verify, name="sms_verify"),
    path("reminders/sms/settings/", sms.update, name="sms_settings"),
    path("reminders/telegram/", telegram.update, name="telegram_settings"),
    # Reading practice (spec 74; 404 until READING_PRACTICE_ENABLED, D-20)
    path("practice/attempt/", practice.attempt, name="practice_attempt"),
    # The car's browse tree for CarPlay / Android Auto (spec 78; CAR_ENABLED, D-19)
    path("car/browse/", voice.car_browse, name="car_browse"),
    # 'Take the challenge' (spec 74; 404 until CHALLENGE_ENABLED, D-20)
    path("challenge/", challenge.page, name="challenge"),
    path("practice/<slug:sefer>/<int:perek>/", practice.page, name="practice"),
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
    # Dedications (spec 59; 404 until DEDICATIONS_ENABLED, D-28)
    path("dedications/new/", dedications.new, name="dedication_new"),
    path("dedications/sponsor/", dedications.sponsor, name="dedication_sponsor"),
    path(
        "dedications/<uuid:public_id>/",
        dedications.manage,
        name="dedication_manage",
    ),
    path(
        "dedications/<uuid:public_id>/take/",
        dedications.take,
        name="dedication_take",
    ),
]
