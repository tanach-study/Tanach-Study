"""A person's decisions on suggested matches (spec 43).

Confirming a suggestion makes (or confirms) an `ImageUse` for that pasuk; rejecting it
is remembered, so `matching.propose` never offers the pair again. Confirming does not
publish: the picture still has to be approved (and, if sensitive, by a reviewer). A
suggestion for a sensitive picture can only be confirmed by a reviewer, the same rule
as approving it (D-2).
"""

from collections.abc import Iterable
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction

from tssite.images.models import ImageSuggestion, ImageUse
from tssite.images.review import can_approve


@dataclass
class Decided:
    done: int = 0
    not_allowed: int = 0
    already_decided: int = 0


@transaction.atomic
def confirm_suggestions(suggestions: Iterable[ImageSuggestion], user: User) -> Decided:
    result = Decided()
    for suggestion in suggestions:
        if suggestion.status != ImageSuggestion.Status.SUGGESTED:
            result.already_decided += 1
            continue
        if not can_approve(user, suggestion.image):
            result.not_allowed += 1
            continue
        use, made = ImageUse.objects.get_or_create(
            image=suggestion.image,
            book=suggestion.book,
            chapter=suggestion.chapter,
            verse_start=suggestion.verse,
            verse_end=suggestion.verse,
            defaults={"status": ImageUse.Status.CONFIRMED, "confirmed_by": user},
        )
        if not made and use.status != ImageUse.Status.CONFIRMED:
            use.status = ImageUse.Status.CONFIRMED
            use.confirmed_by = user
            use.save(update_fields=["status", "confirmed_by"])
        suggestion.status = ImageSuggestion.Status.CONFIRMED
        suggestion.decided_by = user
        suggestion.save(update_fields=["status", "decided_by"])
        result.done += 1
    return result


@transaction.atomic
def reject_suggestions(suggestions: Iterable[ImageSuggestion], user: User) -> Decided:
    result = Decided()
    for suggestion in suggestions:
        if suggestion.status != ImageSuggestion.Status.SUGGESTED:
            result.already_decided += 1
            continue
        suggestion.status = ImageSuggestion.Status.REJECTED
        suggestion.decided_by = user
        suggestion.save(update_fields=["status", "decided_by"])
        result.done += 1
    return result
