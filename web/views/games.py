"""Games (J5c) and Chidon prep (S19), spec 77: /games/ and
/games/<kind>/<scope>/.

Public and the same for everyone (cached database pages). games.js plays from
data in the page and keeps scores on the device (localStorage); a signed-in
player's answers also go to /accounts/quizzes/attempt/. A 404 while
GAMES_ENABLED is off (D-26). Scopes: "all", a sefer ("shofetim"), or a Chidon
syllabus division ("chidon-2027-middle", with CHIDON_TRACK_ENABLED).
"""

from dataclasses import dataclass

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.views.decorators.http import require_GET

from tssite.content.api import GAMES, Game, GameQuestion, game_questions, get_game
from tssite.content.api import scope_sefarim as content_sefarim
from tssite.library.api import BOOKS, SEFER_NAMES
from tssite.schedules.api import CHIDON_YEAR, chidon_enabled, syllabus

from .common import Context, render_page

_TITLES = {book.key: book.english for book in BOOKS}
CHIDON_SCOPE = f"chidon-{CHIDON_YEAR}-"


def _require_games() -> None:
    if not settings.GAMES_ENABLED:
        raise Http404


@dataclass(frozen=True)
class GameScope:
    key: str
    name: str
    hebrew: str
    perakim: tuple[tuple[str, tuple[int, ...]], ...] | None


def _scopes() -> list[GameScope]:
    """Everything, the Chidon divisions (when on), then each sefer with quizzes."""
    found = [GameScope("all", "All of Tanach", "כל התנ״ך", None)]
    chidon = syllabus() if chidon_enabled() else None
    if chidon is not None:
        found += [
            GameScope(
                f"{CHIDON_SCOPE}{d.key}",
                f"Chidon {chidon.year}: {d.name}",
                f"חידון {chidon.year}: {d.hebrew}",
                d.books,
            )
            for d in chidon.divisions
        ]
    found += [
        GameScope(s, _TITLES.get(s, s.title()), SEFER_NAMES.get(s, ""), ((s, ()),))
        for s in content_sefarim()
    ]
    return found


def _scope(key: str) -> GameScope | None:
    return next((s for s in _scopes() if s.key == key), None)


def _questions(game: Game, scope: GameScope) -> list[GameQuestion]:
    return game_questions(game, scope.perakim)


@require_GET
def games(request: HttpRequest) -> HttpResponse:
    _require_games()
    scopes = _scopes()
    listed: list[Context] = []
    for game in GAMES:
        links = [
            {"scope": scope, "count": len(_questions(game, scope))} for scope in scopes
        ]
        listed.append({"game": game, "links": [x for x in links if x["count"]]})
    return render_page(request, "web/games/index.html", {"games": listed})


def _play_data(found: list[GameQuestion]) -> list[dict[str, object]]:
    return [
        {
            "id": g.question.id,
            "kind": g.question.kind,
            "he": g.question.is_hebrew,
            "prompt": g.question.prompt,
            "shown": [[c.index, c.text] for c in g.question.shown],
            "answer": list(g.question.answer),
            "explanation": g.question.explanation,
            "listen_url": g.question.listen_url,
            "listen_label": g.question.listen_label,
            "where": g.where,
            "quiz_url": g.quiz_url,
        }
        for g in found
    ]


@require_GET
def game(request: HttpRequest, kind: str, scope: str) -> HttpResponse:
    _require_games()
    chosen = get_game(kind)
    where = _scope(scope)
    if chosen is None or where is None:
        raise Http404
    found = _questions(chosen, where)
    if not found:
        raise Http404
    return render_page(
        request,
        "web/games/game.html",
        {
            "game": chosen,
            "scope": where,
            "count": len(found),
            "play": _play_data(found),
            "chidon": where.key.startswith(CHIDON_SCOPE),
        },
    )
