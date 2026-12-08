"""AI drafting of study content, behind one interface (decision D-18).

No AI provider or budget has been chosen, so nothing here calls an outside
service. `provider()` returns the configured `DraftingProvider`:

- `AI_DRAFTING_PROVIDER=""` (the default): None, and the drafting commands refuse
  to run;
- `"fake"`: `FakeProvider`, offline and deterministic, for tests and staging.

A real adapter (once D-18 names a provider, a key and a monthly cap) implements
`DraftingProvider.draft` and is added to `PROVIDERS`; it must read its key from
the environment, honour `AI_DRAFTING_MAX_PER_RUN` and never publish anything.

Every draft comes from our own published text (a perek's summary), is saved
with `status=draft`, `ai_drafted=True` and a `source_note`, and shows nowhere
until a person reviews and publishes it in the admin (C-15).
"""

import re
from dataclasses import dataclass
from typing import Literal, Protocol

from django.conf import settings

type Task = Literal["discussion", "shabbat_table", "recap", "flashcards", "quiz"]


@dataclass(frozen=True)
class DraftRequest:
    task: Task
    # What it is about, for the provider's prompt: "Shofetim 6", "Vayeshev"
    title: str
    # Our own published text the draft is made from
    source: str
    language: Literal["en", "he"] = "en"
    count: int = 3


@dataclass(frozen=True)
class DraftItem:
    """One drafted item: a question and its answer, a recap line, a card's two
    sides, or a quiz question (`text` the prompt, `answer` the right choice,
    `choices` the wrong ones)."""

    text: str
    answer: str = ""
    choices: tuple[str, ...] = ()


class DraftingProvider(Protocol):
    name: str

    def draft(self, request: DraftRequest) -> list[DraftItem]: ...


_SENTENCE = re.compile(r"(?<=[.!?׃])\s+")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text.strip()) if len(s.strip()) > 3]


class FakeProvider:
    """Offline stand-in: builds obvious placeholders from the source sentences,
    so the whole pipeline (draft, review, publish, show) can be tried without
    an AI service or any spend."""

    name = "fake"

    def draft(self, request: DraftRequest) -> list[DraftItem]:
        sentences = _sentences(request.source) or [request.title]
        items: list[DraftItem] = []
        for i in range(request.count):
            line = sentences[i % len(sentences)]
            if request.task == "discussion":
                items.append(
                    DraftItem(f"[draft] What does this teach us today: “{line}”?")
                )
            elif request.task == "shabbat_table":
                items.append(
                    DraftItem(
                        f"[draft] {request.title}: what happened here? ({i + 1})",
                        answer=line,
                    )
                )
            elif request.task == "recap":
                items.append(DraftItem(f"[draft] {line}"))
            elif request.task == "flashcards":
                items.append(
                    DraftItem(f"[draft] {request.title}: card {i + 1}?", answer=line)
                )
            else:
                items.append(
                    DraftItem(
                        f"[draft] {request.title}: which is true? ({i + 1})",
                        answer=line,
                        choices=("[draft] not this", "[draft] nor this"),
                    )
                )
        return items


PROVIDERS: dict[str, type[FakeProvider]] = {"fake": FakeProvider}


def provider() -> DraftingProvider | None:
    """The configured provider, or None while D-18 is open (the default)."""
    chosen = PROVIDERS.get(settings.AI_DRAFTING_PROVIDER)
    return chosen() if chosen is not None else None


def source_note(drafting: DraftingProvider, what: str) -> str:
    return f"Drafted by {drafting.name} from {what}; needs a person's review"
