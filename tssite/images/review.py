"""Reviewing pictures: who may approve what, and what approving does.

- Any staff member may approve an ordinary picture.
- A sensitive picture (idols, the Mikdash and its vessels, human remains,
  reconstructed people, AI images, anything a rav should see first) can only be
  approved by a member of the "Image reviewers" group. Decision D-2 is who that
  is; until it is made the group is simply empty.
- Approving a picture also confirms the suggested uses it came with, since a
  person has now looked at it. Rejecting rejects them.
"""

from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from tssite.images.models import REVIEWERS_GROUP, Image, ImageUse


class NotAReviewer(PermissionDenied):
    """A non-reviewer tried to approve a sensitive picture."""


def ensure_reviewers_group() -> Group:
    group, _ = Group.objects.get_or_create(name=REVIEWERS_GROUP)
    return group


def is_reviewer(user: User) -> bool:
    return user.is_active and user.groups.filter(name=REVIEWERS_GROUP).exists()


def can_approve(user: User, image: Image) -> bool:
    """Whether `user` may mark `image` approved."""
    if not (user.is_active and user.is_staff):
        return False
    return is_reviewer(user) if image.sensitive else True


@transaction.atomic
def approve(image: Image, user: User, note: str = "") -> None:
    if not can_approve(user, image):
        raise NotAReviewer(
            "Only members of the Image reviewers group can approve a sensitive picture."
            if image.sensitive
            else "Only staff can approve a picture."
        )
    image.review_status = Image.ReviewStatus.APPROVED
    image.reviewed_by = user
    image.reviewed_at = timezone.now()
    if note:
        image.review_note = note
    image.save(
        update_fields=["review_status", "reviewed_by", "reviewed_at", "review_note"]
    )
    ImageUse.objects.filter(image=image, status=ImageUse.Status.SUGGESTED).update(
        status=ImageUse.Status.CONFIRMED, confirmed_by=user
    )


@transaction.atomic
def reject(image: Image, user: User, note: str = "") -> None:
    if not (user.is_active and user.is_staff):
        raise PermissionDenied("Only staff can reject a picture.")
    image.review_status = Image.ReviewStatus.REJECTED
    image.reviewed_by = user
    image.reviewed_at = timezone.now()
    if note:
        image.review_note = note
    image.save(
        update_fields=["review_status", "reviewed_by", "reviewed_at", "review_note"]
    )
    ImageUse.objects.filter(image=image).exclude(
        status=ImageUse.Status.REJECTED
    ).update(status=ImageUse.Status.REJECTED)


@transaction.atomic
def reset_to_pending(image: Image, note: str = "") -> None:
    """Take a picture back to the review queue (its file or licence changed)."""
    image.review_status = Image.ReviewStatus.PENDING
    image.reviewed_by = None
    image.reviewed_at = None
    if note:
        image.review_note = note
    image.save(
        update_fields=["review_status", "reviewed_by", "reviewed_at", "review_note"]
    )
    ImageUse.objects.filter(image=image, status=ImageUse.Status.CONFIRMED).update(
        status=ImageUse.Status.SUGGESTED, confirmed_by=None
    )
