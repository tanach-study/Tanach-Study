"""A learner's own schedule: pick a track and a start date, see when it ends.

/accounts/schedule/ shows the learner's schedule (or sends them to make one),
/accounts/schedule/new/ makes one, and /accounts/schedule/preview/ is the JSON
the form's script asks for to show the first days and the finish date as the
learner chooses. A learner has one active schedule; making a new one archives
the old (`active=False`), which keeps its history for "My learning".

The days are the public schedules' days (`tssite.schedules.plan`): no class on
Shabbat or yom tov (as kept in the diaspora), Purim or Tisha B'Av.
"""

import datetime
import uuid

from django import forms
from django.conf import settings as django_settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)

from tssite.schedules.api import (
    MediaPref,
    Schedule,
    Track,
    all_tracks,
    finish_date,
    get_track,
    local_today,
    schedule_day,
    sefarim,
    talmud_own_tracks,
    track_of,
    upcoming_days,
    valid_timezone,
)

from .common import Context
from .learner import (
    active_schedule,
    learner_settings,
    long_day,
    render_learner,
    short_day,
    step_views,
)
from .private import bad_request, json_login_required, signed_in_user
from .schedule_tools import tools_context

PREVIEW_DAYS = 7
UNIT_WORDS = {"mishna": "mishnayot", "daf": "dapim", "parasha-part": "parts"}
# How far back a start date may be (to join a cycle already under way)
MAX_DAYS_BACK = 366


PER_DAY = (1, 2, 3, 5)


def _personal_tracks() -> list[Track]:
    """The fixed personal tracks, then the own-pace Mishna track."""
    return [track for track in all_tracks() if track.personal]


def _track_choices() -> list[tuple[str, str]]:
    choices = [(track.key, track.name) for track in _personal_tracks()]
    choices += [(f"sefer:{slug}", title) for slug, title in sefarim()]
    choices += talmud_own_tracks()
    return choices


class ScheduleForm(forms.Form):
    track = forms.ChoiceField()
    start_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    per_day = forms.TypedChoiceField(
        choices=[
            (1, "One perek a day"),
            (2, "Two perakim a day"),
            (3, "Three a day"),
            (5, "Five a day"),
        ],
        coerce=int,
        initial=1,
        widget=forms.RadioSelect,
    )
    timezone = forms.CharField(max_length=64, required=False)

    def __init__(self, *args: object, today: datetime.date, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]  # Form's own signature
        self.today = today
        track = self.fields["track"]
        assert isinstance(track, forms.ChoiceField)
        track.choices = _track_choices()

    def clean_start_date(self) -> datetime.date:
        start = self.cleaned_data["start_date"]
        assert isinstance(start, datetime.date)
        if start < self.today - datetime.timedelta(days=MAX_DAYS_BACK):
            raise forms.ValidationError("Choose a start date within the last year.")
        if start > self.today + datetime.timedelta(days=MAX_DAYS_BACK):
            raise forms.ValidationError("Choose a start date within the next year.")
        return start

    def clean_timezone(self) -> str:
        name = self.cleaned_data.get("timezone") or "UTC"
        assert isinstance(name, str)
        return name if valid_timezone(name) else "UTC"


def _user(request: HttpRequest) -> User:
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    return user


def _learner_today(user: User) -> datetime.date:
    return local_today(learner_settings(user).timezone, timezone.now())


@login_required
@require_GET
def schedule_home(request: HttpRequest) -> HttpResponse:
    user = _user(request)
    schedule = active_schedule(user)
    if schedule is None:
        return redirect("my_schedule_new")
    track = track_of(schedule.track)
    units = track.units()
    pauses = list(schedule.schedulepause_set.all())
    today = local_today(schedule.timezone, timezone.now())
    plan = schedule_day(schedule, today, pauses, units)
    finish = finish_date(schedule.start_date, schedule.per_day, len(units), pauses)
    coming = upcoming_days(
        max(today, schedule.start_date),
        schedule.per_day,
        units[plan.done_before :],
        PREVIEW_DAYS,
        pauses,
    )
    views = step_views([unit for _day, chunk in coming for unit in chunk])
    by_unit = {view.unit_id: view for view in views}
    context: Context = {
        "page_title": "Your schedule",
        "schedule": schedule,
        "track": track,
        "plan": plan,
        "started": long_day(schedule.start_date),
        "finish": long_day(finish) if finish else None,
        "per_day_label": "perek" if schedule.per_day == 1 else "perakim",
        "coming": [
            {
                "date": short_day(day),
                "today": day == today,
                "steps": [by_unit[u.unit_id] for u in chunk if u.unit_id in by_unit],
            }
            for day, chunk in coming
        ],
    }
    context["print_enabled"] = django_settings.PRINT_CENTER_ENABLED
    context.update(tools_context(request, schedule))
    return render_learner(request, "learner/schedule.html", context, "schedule")


@login_required
@require_http_methods(["GET", "POST"])
def schedule_new(request: HttpRequest) -> HttpResponse:
    user = _user(request)
    today = _learner_today(user)
    current = active_schedule(user)
    if request.method == "POST":
        data = request.POST.copy()
        if data.get("track") == "sefer":  # "One sefer" without the script
            data["track"] = data.get("sefer", "")
        if data.get("track") == "talmud":  # "One masechet" without the script
            data["track"] = data.get("masechet", "")
        form = ScheduleForm(data, today=today)
        if form.is_valid():
            _create(user, form)
            return redirect(_after_create())
    else:
        form = ScheduleForm(
            today=today,
            initial={
                "track": current.track if current else "nach",
                "start_date": today,
                "per_day": current.per_day if current else 1,
            },
        )
    context: Context = {
        "page_title": "Start a schedule",
        "form": form,
        "tracks": _personal_tracks(),
        "sefarim": sefarim(),
        "masechtot": talmud_own_tracks(),
        "current": current,
        "selected_track": form["track"].value() or "nach",
        "selected_per_day": str(form["per_day"].value() or 1),
        "start_value": form["start_date"].value(),
    }
    status = 400 if form.is_bound else 200
    return render_learner(
        request, "learner/schedule_new.html", context, "schedule", status=status
    )


def _after_create() -> str:
    return "/accounts/today/"


def _create(user: User, form: ScheduleForm) -> Schedule:
    data = form.cleaned_data
    track = get_track(str(data["track"])) or track_of("nach")
    zone = str(data["timezone"])
    with transaction.atomic():
        Schedule.objects.personal().filter(owner=user, active=True).update(active=False)
        schedule = Schedule.objects.create(
            owner=user,
            name=f"{track.name}",
            track=track.key,
            start_date=data["start_date"],
            per_day=int(data["per_day"]),
            timezone=zone,
        )
        settings = learner_settings(user)
        if settings.timezone != zone:
            settings.timezone = zone
            settings.save(update_fields=["timezone"])
    return schedule


@require_GET
@json_login_required
def schedule_preview(request: HttpRequest, user: User) -> HttpResponse:
    """GET ?track=nach&start=2026-12-07&per_day=1: the first days of such a
    schedule, how many perakim it has and the day it would finish."""
    track = get_track(request.GET.get("track", ""))
    try:
        start = datetime.date.fromisoformat(request.GET.get("start", ""))
        per_day = int(request.GET.get("per_day", "1"))
    except ValueError:
        return bad_request("start must be YYYY-MM-DD and per_day a number")
    if track is None or per_day not in PER_DAY:
        return bad_request("unknown track or per_day")
    units = track.units()
    coming = upcoming_days(start, per_day, units, PREVIEW_DAYS)
    views = {v.unit_id: v for v in step_views([u for _d, c in coming for u in c])}
    finish = finish_date(start, per_day, len(units))
    return JsonResponse(
        {
            "track": track.name,
            "total": len(units),
            "unit_word": UNIT_WORDS.get(track.unit_kind, "perakim"),
            "finish": finish.isoformat() if finish else None,
            "finish_label": long_day(finish) if finish else None,
            "days": [
                {
                    "date": day.isoformat(),
                    "label": short_day(day),
                    "perakim": [
                        {
                            "label": views[u.unit_id].label,
                            "hebrew": views[u.unit_id].hebrew,
                        }
                        for u in chunk
                        if u.unit_id in views
                    ],
                }
                for day, chunk in coming
            ],
        }
    )


@login_required
@require_POST
def schedule_media(request: HttpRequest, schedule_id: uuid.UUID) -> HttpResponse:
    """POST /accounts/schedule/<id>/media/ with `media=listen|watch`: whether Today
    and the daily message lead with the audio or the video. Only the owner of a
    schedule can change it (anyone else gets a 404). Works as a plain form post,
    and answers JSON when asked for it."""
    user = _user(request)
    choice = request.POST.get("media", "")
    if choice not in MediaPref.values:
        return bad_request("media must be listen or watch")
    changed = (
        Schedule.objects.personal()
        .filter(pk=schedule_id, owner=user)
        .update(media_pref=choice)
    )
    if not changed:
        raise Http404
    if "application/json" in request.headers.get("Accept", ""):
        return JsonResponse({"media": choice})
    return redirect("my_schedule")
