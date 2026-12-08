"""The AI model behind Ask, behind one small interface (decision D-18).

`AnswerModel.complete(system, prompt)` returns the text and what it cost. Two
implementations:

* `FakeModel`: no network. It writes one sentence per passage it is given,
  quoting the passage and citing it, the way the real model is told to. Tests
  and local development use it, and it is what `ASK_PROVIDER=fake` picks.
* `OpenAICompatibleModel`: any provider with an OpenAI-style
  `/chat/completions` endpoint (OpenAI, and most others offer one). It is used
  only when `ASK_PROVIDER=openai` *and* `ASK_API_KEY` is set; without a key it
  refuses to start. Nothing in CI or the tests ever calls it.

Which provider, which model and the monthly budget are Jesse's decision (D-18);
no account or key exists yet.
"""

import json
import re
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from django.conf import settings
from pydantic import BaseModel


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    # Hundredths of a cent, for the daily budget cap
    cost_centicents: int


class AnswerModel(Protocol):
    name: str

    def complete(self, system: str, prompt: str) -> Reply: ...


class ProviderNotConfigured(Exception):
    """The settings name a provider that cannot run (no key, unknown name)."""


_PASSAGE = re.compile(r"^\[c:(\d+)\] (.*)$", re.MULTILINE)


class FakeModel:
    """Deterministic and offline: quotes the first sentence of up to three
    passages, each with its citation."""

    name = "fake"

    def complete(self, system: str, prompt: str) -> Reply:
        sentences = []
        for chunk_id, text in _PASSAGE.findall(prompt)[:3]:
            first = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]
            sentences.append(f"{first.rstrip('.!?')}. [c:{chunk_id}]")
        return Reply(text=" ".join(sentences), model=self.name, cost_centicents=0)


class _Message(BaseModel):
    content: str


class _Choice(BaseModel):
    message: _Message


class _Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class _Completion(BaseModel):
    choices: list[_Choice]
    usage: _Usage = _Usage()
    model: str = ""


class OpenAICompatibleModel:
    """A chat-completions call over HTTPS with the standard library (no SDK)."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        input_centicents_per_1k: int,
        output_centicents_per_1k: int,
        timeout: float = 20.0,
    ) -> None:
        if not api_key:
            raise ProviderNotConfigured("ASK_API_KEY is not set")
        self.api_key = api_key
        self.name = model
        self.base_url = base_url.rstrip("/")
        self.input_rate = input_centicents_per_1k
        self.output_rate = output_centicents_per_1k
        self.timeout = timeout

    def complete(self, system: str, prompt: str) -> Reply:
        body = json.dumps(
            {
                "model": self.name,
                "temperature": 0,
                "max_tokens": 400,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            }
        ).encode()
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            completion = _Completion.model_validate_json(response.read())
        usage = completion.usage
        cost = (
            usage.prompt_tokens * self.input_rate
            + usage.completion_tokens * self.output_rate
        ) // 1000
        text = completion.choices[0].message.content if completion.choices else ""
        return Reply(
            text=text, model=completion.model or self.name, cost_centicents=cost
        )


def default_model() -> AnswerModel:
    """The model the settings pick. `fake` unless ASK_PROVIDER says otherwise."""
    provider = settings.ASK_PROVIDER
    if provider == "fake":
        return FakeModel()
    if provider == "openai":
        return OpenAICompatibleModel(
            api_key=settings.ASK_API_KEY,
            model=settings.ASK_MODEL,
            base_url=settings.ASK_API_BASE,
            input_centicents_per_1k=settings.ASK_INPUT_CENTICENTS_PER_1K,
            output_centicents_per_1k=settings.ASK_OUTPUT_CENTICENTS_PER_1K,
        )
    raise ProviderNotConfigured(f"unknown ASK_PROVIDER {provider!r}")
