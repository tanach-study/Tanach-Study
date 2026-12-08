"""The private, per-learner pages and endpoints, all under /accounts/.

Included from tsAdmin/urls.py before allauth's URLs. None of these is wrapped in
static_page or db_page: they are different for every learner and must never be
cached (CloudFront does not cache /accounts/*, and AccountsMiddleware sends
no-store). Each feature adds its routes here.
"""

from django.urls import path

from .views import (
    accounts,
    challenge,
    devices,
    follows,
    groups,
    me,
    my_schedule,
    practice,
    private,
    progress,
    reminders,
    schedule_tools,
    siyum,
    sms,
    teamim,
    telegram,
    today,
    voice,
    whatsapp,
)
from .views import (
    print as print_views,
)

urlpatterns = [
    path("whoami/", private.whoami, name="whoami"),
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
    # The week's printable packet for the schedules the learner keeps (spec 23)
    path("print/week/", print_views.my_week, name="my_print_week"),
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
]
