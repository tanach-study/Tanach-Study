"""A signed-in learner's quiz answers (spec 63): graded here, not trusted
from the page, and kept only for the learner (no leaderboard)."""

from django.contrib.auth.models import User

from tssite.content.api import grade
from tssite.progress.models import QuizAttempt


def save_attempt(user: User, question_id: int, given: list[int]) -> bool | None:
    """Grade and save one answer. None if there is no such published question."""
    correct = grade(question_id, given)
    if correct is None:
        return None
    QuizAttempt.objects.create(user=user, question_id=question_id, correct=correct)
    return correct
