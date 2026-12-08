"""Games (J5c, spec 77) built on published quiz questions: no new content.

* who-said: "Who said it?" questions, one after another
* order: put the events in order
* speed: a two-minute round of multiple-choice and who-said questions

A scope narrows the questions to perakim: everything, one sefer, or a list of
(sefer, perakim) such as a Chidon syllabus division. Map games wait for spec
44's places. Only questions of published quizzes are used (C-15, D-26).
"""

from collections.abc import Iterable
from dataclasses import dataclass

from tssite.content.models import Quiz, QuizQuestion, Status
from tssite.content.quizzes import QuestionView, question_view

# The most questions one game page carries
MAX_QUESTIONS = 40


@dataclass(frozen=True)
class Game:
    key: str
    name: str
    hebrew: str
    description: str
    kinds: tuple[str, ...]
    seconds: int = 0


GAMES: tuple[Game, ...] = (
    Game(
        "who-said",
        "Who said it?",
        "מי אמר?",
        "A line from the perek: who said it?",
        ("who_said",),
    ),
    Game(
        "order",
        "Put it in order",
        "מה קודם?",
        "Put the events of the perek in the order they happen.",
        ("order",),
    ),
    Game(
        "speed",
        "Speed round",
        "סבב מהיר",
        "As many as you can in two minutes.",
        ("mc", "who_said"),
        seconds=120,
    ),
)
_GAMES = {game.key: game for game in GAMES}


def get_game(key: str) -> Game | None:
    return _GAMES.get(key)


@dataclass(frozen=True)
class GameQuestion:
    question: QuestionView
    where: str
    quiz_url: str


# A scope: None for everything, else (sefer, perakim) pairs; empty perakim
# means the whole sefer
type Scope = Iterable[tuple[str, Iterable[int]]] | None


def _in_scope(quiz: Quiz, scope: dict[str, set[int]] | None) -> bool:
    if scope is None:
        return True
    sefer = quiz.unit.book.slug if quiz.unit else (quiz.book.slug if quiz.book else "")
    if sefer not in scope:
        return False
    perakim = scope[sefer]
    if not perakim or quiz.unit is None:
        # the whole sefer, or a quiz on the whole sefer
        return True
    return quiz.unit.slug.isdecimal() and int(quiz.unit.slug) in perakim


def game_questions(game: Game, scope: Scope = None) -> list[GameQuestion]:
    """The published questions a game plays, at most MAX_QUESTIONS, in quiz
    order (games.js shuffles them)."""
    wanted = None if scope is None else {s: set(p) for s, p in scope}
    rows = (
        QuizQuestion.objects.filter(quiz__status=Status.PUBLISHED, kind__in=game.kinds)
        .select_related(
            "quiz__unit__book",
            "quiz__book",
            "recording__part__unit__book",
            "recording__teacher",
        )
        .order_by("quiz__sort", "quiz_id", "sort", "id")
    )
    found: list[GameQuestion] = []
    for row in rows:
        if not _in_scope(row.quiz, wanted):
            continue
        found.append(
            GameQuestion(
                question=question_view(row),
                where=row.quiz.title,
                quiz_url=f"/quizzes/{row.quiz_id}/",
            )
        )
        if len(found) >= MAX_QUESTIONS:
            break
    return found


def scope_sefarim() -> list[str]:
    """Sefarim with published quizzes (for the games page's scopes)."""
    slugs: set[str] = set()
    for quiz in Quiz.objects.filter(status=Status.PUBLISHED).select_related(
        "unit__book", "book"
    ):
        if quiz.unit is not None:
            slugs.add(quiz.unit.book.slug)
        elif quiz.book is not None:
            slugs.add(quiz.book.slug)
    return sorted(slugs)
