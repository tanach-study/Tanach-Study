"""The public surface of `tssite.people`: teachers and how their names are written."""

from tssite.people.models import Teacher
from tssite.people.names import (
    display_name,
    initials,
    player_name,
    reader_name,
    teacher_slug,
)

__all__ = [
    "Teacher",
    "display_name",
    "initials",
    "player_name",
    "reader_name",
    "teacher_slug",
]
