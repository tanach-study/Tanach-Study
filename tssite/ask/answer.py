"""Writing the short answer, and checking it.

The model sees only the passages retrieval found (each tagged `[c:<id>]`) and
the pesukim they name. It must cite a passage id after every sentence. The
server then keeps only the sentences that cite a passage it was given, drops
the tags, and if nothing is left there is no written answer, only the Listen
links. So a sentence that is not grounded in one of our classes never reaches a
learner (spec 52; Jesse, Nov 19: "built only from matched recordings").
"""

import re
from dataclasses import dataclass

from tssite.ask.providers import AnswerModel
from tssite.ask.retrieve import Hit
from tssite.ask.sefaria import PasukText

LABEL = "Summary of our classes. Listen to the teacher for the full answer."
LABEL_HE = "סיכום מהשיעורים שלנו. לתשובה המלאה, הקשיבו למורה."
MAX_SENTENCES = 4

SYSTEM = """You answer questions about Tanach for Tanach Study, a free Torah-learning site.
Use ONLY the numbered class passages below. Never add facts that are not in them.
Write at most 3 short sentences. Begin with "This is what I think it is:" (in Hebrew, "כך נראה לי:") .
After EVERY sentence write the id of the passage it comes from, like [c:12].
Answer in the language of the question (Hebrew or English).
If the passages do not answer the question, reply with exactly: NO_ANSWER"""

_CITATIONS = re.compile(r"(?:\s*\[c:\d+\][.,;]?)+")
_ID = re.compile(r"\[c:(\d+)\]")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Written:
    body: str
    cited: list[int]
    model: str
    cost_centicents: int


def prompt_for(question: str, hits: list[Hit], verses: list[PasukText]) -> str:
    passages = "\n".join(
        f"[c:{hit.chunk_id}] {' '.join(hit.text.split())}" for hit in hits
    )
    texts = "\n".join(
        f"{v.label} ({v.label_he}): {v.hebrew} / {v.english}" for v in verses
    )
    parts = [f"Question: {question}", "", "Class passages:", passages]
    if texts:
        parts += ["", "Pesukim the passages name:", texts]
    return "\n".join(parts)


def checked(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """(the sentences that cite an allowed passage, without their tags; the
    passage ids cited, in order).

    A run of tags closes the sentence just before it. Text with no tag after
    it, and a sentence whose tags name only passages the model was not given,
    are dropped: only the last sentence before a tag counts as cited."""
    kept: list[str] = []
    cited: list[int] = []
    start = 0
    for run in _CITATIONS.finditer(text):
        segment = text[start : run.start()]
        start = run.end()
        good = [int(n) for n in _ID.findall(run.group()) if int(n) in allowed]
        sentences = [s for s in _SENTENCE_END.split(segment.strip()) if s.strip()]
        if not good or not sentences:
            continue
        sentence = " ".join(sentences[-1].split())
        if sentence[-1] not in ".!?":
            sentence += "."
        kept.append(sentence)
        cited.extend(n for n in good if n not in cited)
        if len(kept) >= MAX_SENTENCES:
            break
    return " ".join(kept), cited


def write_answer(
    model: AnswerModel, question: str, hits: list[Hit], verses: list[PasukText]
) -> Written:
    reply = model.complete(SYSTEM, prompt_for(question, hits, verses))
    if reply.text.strip() == "NO_ANSWER":
        return Written("", [], reply.model, reply.cost_centicents)
    body, cited = checked(reply.text, {hit.chunk_id for hit in hits})
    return Written(body, cited, reply.model, reply.cost_centicents)
