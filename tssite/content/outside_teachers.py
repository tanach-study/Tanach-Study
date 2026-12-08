"""J19g (spec 80): Ask also searching outside teachers who gave permission
(R. Alex Israel, for example). Ask itself (spec 52) is not in this code yet, so
this is the piece it will call: an index interface, an empty default, and the
permission filter. Nothing is transcribed or indexed until a teacher's
permission is recorded (decision D-10) and their key is in
ASK_OUTSIDE_TEACHERS."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from django.conf import settings


@dataclass(frozen=True)
class OutsidePassage:
    teacher_key: str
    teacher: str
    title: str
    url: str
    at_seconds: int | None
    text: str


class OutsideIndex(Protocol):
    def search(self, query: str, limit: int) -> Sequence[OutsidePassage]: ...


class EmptyIndex:
    """No outside teacher is indexed yet."""

    def search(self, query: str, limit: int) -> Sequence[OutsidePassage]:
        return []


def permitted_teachers() -> frozenset[str]:
    return frozenset(settings.ASK_OUTSIDE_TEACHERS)


def outside_passages(
    query: str, index: OutsideIndex | None = None, limit: int = 5
) -> list[OutsidePassage]:
    """Passages from permitted outside teachers only; [] while none is."""
    allowed = permitted_teachers()
    if not allowed or not query.strip():
        return []
    found = (index or EmptyIndex()).search(query, limit * 3)
    return [p for p in found if p.teacher_key in allowed][:limit]
