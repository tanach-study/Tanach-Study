"""Learning together (spec 72). Private pages under /accounts/groups/ (never
cached), and the public invite landing /g/<token>/ (noindex; it shows only the
group's name, and joining needs sign-in).

GET  /accounts/groups/                          my groups, and start one
POST /accounts/groups/new/
GET  /accounts/groups/<id>/                     members' progress, invite link, goal
POST /accounts/groups/<id>/leave/ | hide/ | invite/ | goal/ | remove/<member>/
GET  /accounts/groups/join/<token>/             confirm; POST joins

All 404 while GROUPS_ENABLED is off (decision D-21).
"""

import uuid
from collections.abc import Callable
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from tssite.catalog.api import nach_units_by_sefer
from tssite.library.api import SEFER_NAMES
from tssite.progress.api import (
    GroupError,
    GroupMember,
    LearningGroup,
    add_child,
    child_of,
    child_recent,
    create_group,
    group_by_token,
    group_progress,
    groups_of,
    join,
    leaderboard,
    leave,
    mark_child_learned,
    membership,
    new_invite,
    remove_member,
    set_goal,
    set_hidden,
    set_leaderboard,
)
from tssite.schedules.api import Schedule, featured_schedules, local_today

from .common import Context
from .learner import learner_settings, render_learner
from .marketing import base_context
from .private import signed_in_user

KINDS = [
    ("chavruta", "A chavruta (two or three friends)"),
    ("family", "A family"),
    ("shul", "A shul or community"),
    ("class", "A class or school"),
]


def groups_on() -> None:
    if not settings.GROUPS_ENABLED:
        raise Http404


type GroupView = Callable[[HttpRequest, GroupMember], HttpResponse]


def member_view(view: GroupView) -> Callable[[HttpRequest, uuid.UUID], HttpResponse]:
    """Call `view` with the signed-in learner's membership of the group (404 for a
    group they are not in, or while groups are off)."""

    @login_required
    @wraps(view)
    def wrapped(request: HttpRequest, group_id: uuid.UUID) -> HttpResponse:
        groups_on()
        user = signed_in_user(request)
        if user is None:
            raise PermissionDenied
        member = membership(user, group_id)
        if member is None:
            raise Http404
        return view(request, member)

    return wrapped


def _owner(member: GroupMember) -> LearningGroup:
    group = member.group
    if group.owner_id != member.user_id:
        raise PermissionDenied
    return group


def invite_url(request: HttpRequest, group: LearningGroup) -> str:
    return f"{settings.REMINDER_SITE_URL or request.build_absolute_uri('/').rstrip('/')}/g/{group.invite_token}/"


@login_required
@require_GET
def group_list(request: HttpRequest) -> HttpResponse:
    groups_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    context: Context = {
        "page_title": "Learning together",
        "groups": [
            {
                "url": f"/accounts/groups/{g.pk}/",
                "name": g.name,
                "kind": g.get_kind_display(),
                "size": g.members.count(),
                "schedule": g.schedule.name if g.schedule else "",
            }
            for g in groups_of(user)
        ],
        "kinds": KINDS,
        "schedules": [(str(s.pk), s.name) for s in featured_schedules()],
        "error": request.GET.get("error", ""),
    }
    return render_learner(request, "accounts/groups/list.html", context, "me")


@login_required
@require_POST
def group_new(request: HttpRequest) -> HttpResponse:
    groups_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    schedule: Schedule | None = None
    wanted = request.POST.get("schedule", "")
    if wanted:
        schedule = (
            featured_schedules().filter(pk=wanted).first() if _uuid(wanted) else None
        )
    try:
        group = create_group(
            user, request.POST.get("name", ""), request.POST.get("kind", ""), schedule
        )
    except GroupError as error:
        return render_learner(
            request,
            "accounts/groups/list.html",
            {
                "page_title": "Learning together",
                "groups": [],
                "kinds": KINDS,
                "schedules": [(str(s.pk), s.name) for s in featured_schedules()],
                "error": str(error),
            },
            "me",
            status=400,
        )
    return redirect(f"/accounts/groups/{group.pk}/")


def _uuid(text: str) -> bool:
    try:
        uuid.UUID(text)
    except ValueError:
        return False
    return True


def detail_context(request: HttpRequest, member: GroupMember) -> Context:
    group = member.group
    user = member.user
    today = local_today(learner_settings(user).timezone, timezone.now())
    progress = group_progress(group, user, today)
    context: Context = {
        "page_title": group.name,
        "group": {
            "id": str(group.pk),
            "name": group.name,
            "kind": group.kind,
            "kind_label": group.get_kind_display(),
            "schedule": group.schedule.name if group.schedule else "",
            "schedule_url": f"/schedules/{group.schedule.slug}/"
            if group.schedule and group.schedule.slug
            else "",
            "goal_label": group.goal_label,
        },
        "progress": progress,
        "me": member,
        "is_owner": group.owner_id == user.pk,
        "invite_url": invite_url(request, group),
    }
    # Leaderboards (S23): the owner's choice, and only with the flag on (D-21)
    if settings.GROUP_LEADERBOARDS_ENABLED:
        context["leaderboards_on"] = True
        context["leaderboard"] = leaderboard(group, user, today)
        context["leaderboard_opt_in"] = group.leaderboard_opt_in
    # Family mode (S25): the parent's children, by name (D-21)
    if settings.FAMILY_MODE_ENABLED and group.kind == LearningGroup.Kind.FAMILY:
        children = group.members.filter(user=user, role=GroupMember.Role.CHILD)
        context["family_on"] = True
        context["children"] = [
            {
                "id": child.pk,
                "name": child.display_name,
                "recent": [
                    f"{row.unit.book.title or row.unit.book.slug} {row.unit.slug}"
                    for row in child_recent(child)
                ],
            }
            for child in children
        ]
        context["sefarim"] = [
            {"slug": s.slug, "title": s.title, "hebrew": SEFER_NAMES.get(s.slug, "")}
            for s in nach_units_by_sefer()
        ]
        context["family_error"] = request.GET.get("family", "")
    return context


@member_view
@require_GET
def group_detail(request: HttpRequest, member: GroupMember) -> HttpResponse:
    return render_learner(
        request, "accounts/groups/detail.html", detail_context(request, member), "me"
    )


@member_view
@require_POST
def group_leave(request: HttpRequest, member: GroupMember) -> HttpResponse:
    leave(member.user, member.group)
    return redirect("/accounts/groups/")


@member_view
@require_POST
def group_hide(request: HttpRequest, member: GroupMember) -> HttpResponse:
    set_hidden(member, request.POST.get("hide") == "1")
    return redirect(f"/accounts/groups/{member.group_id}/")


@member_view
@require_POST
def group_invite(request: HttpRequest, member: GroupMember) -> HttpResponse:
    new_invite(_owner(member))
    return redirect(f"/accounts/groups/{member.group_id}/")


@member_view
@require_POST
def group_goal(request: HttpRequest, member: GroupMember) -> HttpResponse:
    group = _owner(member)
    text = request.POST.get("perakim", "").strip()
    try:
        set_goal(group, int(text) if text else None, request.POST.get("label", ""))
    except (ValueError, GroupError):
        return redirect(f"/accounts/groups/{group.pk}/?error=goal")
    return redirect(f"/accounts/groups/{group.pk}/")


@login_required
@require_POST
def group_remove(
    request: HttpRequest, group_id: uuid.UUID, member_id: int
) -> HttpResponse:
    groups_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    member = membership(user, group_id)
    if member is None:
        raise Http404
    remove_member(_owner(member), member_id)
    return redirect(f"/accounts/groups/{group_id}/")


@login_required
@require_http_methods(["GET", "POST"])
def group_join(request: HttpRequest, token: uuid.UUID) -> HttpResponse:
    groups_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    group = group_by_token(token)
    if group is None:
        raise Http404
    if request.method == "POST":
        try:
            joined = join(user, token)
        except GroupError as error:
            return render_learner(
                request,
                "accounts/groups/join.html",
                {"page_title": "Join", "group": group, "error": str(error)},
                "me",
                status=400,
            )
        return redirect(f"/accounts/groups/{joined.group_id}/")
    context: Context = {
        "page_title": f"Join {group.name}",
        "group": group,
        "already": membership(user, group.pk) is not None,
    }
    return render_learner(request, "accounts/groups/join.html", context, "me")


def invite_landing(request: HttpRequest, token: uuid.UUID) -> HttpResponse:
    """GET /g/<token>/: public and the same for everyone (it never reads
    request.user), noindex."""
    groups_on()
    group = group_by_token(token)
    if group is None:
        raise Http404
    context = base_context(request, group.name, f"/g/{token}/")
    context.update(
        {
            "group_name": group.name,
            "group_kind": group.get_kind_display(),
            "join_url": f"/accounts/groups/join/{token}/",
        }
    )
    response = render(request, "web/group_invite.html", context)
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@member_view
@require_POST
def group_leaderboard(request: HttpRequest, member: GroupMember) -> HttpResponse:
    if not settings.GROUP_LEADERBOARDS_ENABLED:
        raise Http404
    set_leaderboard(_owner(member), request.POST.get("on") == "1")
    return redirect(f"/accounts/groups/{member.group_id}/")


def _family_on(member: GroupMember) -> None:
    if (
        not settings.FAMILY_MODE_ENABLED
        or member.group.kind != LearningGroup.Kind.FAMILY
    ):
        raise Http404


@member_view
@require_POST
def child_add(request: HttpRequest, member: GroupMember) -> HttpResponse:
    _family_on(member)
    try:
        add_child(member, request.POST.get("name", ""))
    except GroupError:
        return redirect(f"/accounts/groups/{member.group_id}/?family=name")
    return redirect(f"/accounts/groups/{member.group_id}/")


def _unit_id(sefer: str, perek: str) -> int | None:
    for found in nach_units_by_sefer():
        if found.slug == sefer:
            for unit_id, slug in found.units:
                if slug == perek.strip():
                    return unit_id
    return None


@login_required
@require_POST
def child_learned(
    request: HttpRequest, group_id: uuid.UUID, child_id: int
) -> HttpResponse:
    groups_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    member = membership(user, group_id)
    if member is None:
        raise Http404
    _family_on(member)
    child = child_of(member, child_id)
    if child is None:
        raise Http404
    unit_id = _unit_id(request.POST.get("sefer", ""), request.POST.get("perek", ""))
    if unit_id is None:
        return redirect(f"/accounts/groups/{group_id}/?family=perek")
    today = local_today(learner_settings(user).timezone, timezone.now())
    mark_child_learned(child, unit_id, today)
    return redirect(f"/accounts/groups/{group_id}/")


@login_required
@require_POST
def child_remove(
    request: HttpRequest, group_id: uuid.UUID, child_id: int
) -> HttpResponse:
    groups_on()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    member = membership(user, group_id)
    if member is None:
        raise Http404
    _family_on(member)
    child = child_of(member, child_id)
    if child is None:
        raise Http404
    child.delete()
    return redirect(f"/accounts/groups/{group_id}/")
