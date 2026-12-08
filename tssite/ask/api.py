"""The public surface of `tssite.ask`: Ask's answers, its index and its tables."""

from tssite.ask.answer import LABEL, LABEL_HE, checked
from tssite.ask.index import (
    IndexReport,
    Passage,
    Segment,
    import_pilot_file,
    passages,
    publish_recording,
    replace_chunks,
)
from tssite.ask.models import Answer, Question, TeacherQuestion, TranscriptChunk
from tssite.ask.normalize import question_hash, search_text
from tssite.ask.providers import (
    AnswerModel,
    FakeModel,
    OpenAICompatibleModel,
    ProviderNotConfigured,
    Reply,
    default_model,
)
from tssite.ask.retrieve import (
    Hit,
    PostgresRetriever,
    PythonRetriever,
    Retriever,
    default_retriever,
)
from tssite.ask.sefaria import PasukText, pasuk, verses_named
from tssite.ask.service import (
    AskDisabled,
    AskResult,
    Listen,
    RateLimited,
    ask,
    check_rate,
    flag_answer,
    is_hebrew,
    listen_links,
    published_chunk_count,
    spent_today,
    visitor_key,
)

__all__ = [
    "LABEL",
    "LABEL_HE",
    "Answer",
    "AnswerModel",
    "AskDisabled",
    "AskResult",
    "FakeModel",
    "Hit",
    "IndexReport",
    "Listen",
    "OpenAICompatibleModel",
    "Passage",
    "PasukText",
    "PostgresRetriever",
    "ProviderNotConfigured",
    "PythonRetriever",
    "Question",
    "RateLimited",
    "Reply",
    "Retriever",
    "Segment",
    "TeacherQuestion",
    "TranscriptChunk",
    "ask",
    "check_rate",
    "checked",
    "default_model",
    "default_retriever",
    "flag_answer",
    "import_pilot_file",
    "is_hebrew",
    "listen_links",
    "passages",
    "pasuk",
    "publish_recording",
    "published_chunk_count",
    "question_hash",
    "replace_chunks",
    "search_text",
    "spent_today",
    "verses_named",
    "visitor_key",
]
