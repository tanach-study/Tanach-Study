"""Search: a reference jumps to its perek; Hebrew finds the exact phrase in the
text, with the class that teaches each place; words find classes and teachers.

Everyone sees the same results (no sign-in, no per-person ordering), so the
pages can be cached, and none are for search engines to index.
"""

import re
from urllib.parse import quote, urlencode

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect

from tssite.catalog.api import (
    catalog,
    lesson_label,
    lesson_path,
    lessons_by_id,
    programs,
    search,
    teachers,
)
from tssite.core.paths import perek_path
from tssite.library.api import (
    MAX_HITS,
    BookInfo,
    Reference,
    VerseHit,
    books_named,
    gematriya,
    hint_for,
    parse_reference,
    phrase_search,
    sefaria_url,
)
from tssite.transcripts.api import clock, language_of, search_transcripts

from .common import Context, render_page

PROGRAM = "tanachstudy"
MAX_QUERY = 200
SCOPES = (
    ("tanach", "All of Tanach"),
    ("torah", "Torah"),
    ("neviim", "Neviim"),
    ("ketuvim", "Ketuvim"),
)
_HEBREW = re.compile(r"[\u0590-\u05ff]")
_SOFT = re.compile(r"[\u0591-\u05c7]")


def _noindex(response: HttpResponse) -> HttpResponse:
    response["X-Robots-Tag"] = "noindex"
    return response


def _query(request: HttpRequest) -> str:
    return " ".join(request.GET.get("q", "").split())[:MAX_QUERY]


def _split(query: str) -> tuple[str, str]:
    """(the Hebrew words, the rest) of a mixed query like "Yehoshua חזק ואמץ"."""
    hebrew: list[str] = []
    other: list[str] = []
    for word in query.split():
        (hebrew if _HEBREW.search(word) else other).append(word)
    return " ".join(hebrew), " ".join(other)


def _is_nach(book: BookInfo) -> bool:
    return book.file != "torah"


def _where(reference: Reference) -> tuple[str, bool]:
    """(address, is it on another site) of what a reference points at."""
    book = reference.book
    if _is_nach(book):
        if reference.chapter:
            return perek_path(book.key, str(reference.chapter)), False
        return catalog.sefer_path(book.key), False
    return sefaria_url(book.key, str(reference.chapter or 1)) or "", True


def _reference_cards(references: list[Reference]) -> list[Context]:
    cards: list[Context] = []
    for reference in references:
        url, external = _where(reference)
        hebrew = reference.book.hebrew
        if reference.chapter:
            hebrew += f" {gematriya(reference.chapter)}"
        cards.append(
            {
                "label": reference.label(),
                "hebrew": hebrew,
                "url": url,
                "external": external,
            }
        )
    return cards


def _hit_rows(hits: list[VerseHit]) -> list[Context]:
    classes = search.perek_classes(
        {(h.book.key, str(h.chapter)) for h in hits if _is_nach(h.book)}
    )
    rows: list[Context] = []
    for hit in hits:
        nach = _is_nach(hit.book)
        url = (
            perek_path(hit.book.key, str(hit.chapter))
            if nach
            else sefaria_url(hit.book.key, str(hit.chapter)) or ""
        )
        rows.append(
            {
                "label": hit.label(),
                "hebrew": (
                    f"{hit.book.hebrew} {gematriya(hit.chapter)}:{gematriya(hit.verse)}"
                ),
                "html": hit.html,
                "url": url,
                "external": not nach,
                "taught": classes.get((hit.book.key, str(hit.chapter))),
            }
        )
    return rows


def _other_sites(phrase: str) -> Context:
    """Where to look for the roots and similar phrases (the in-house root search
    waits for access to Dicta, D-24)."""
    return {
        "sefaria": "https://www.sefaria.org/search?"
        + urlencode(
            {"q": phrase, "tab": "text", "tvar": 1, "tsort": "relevance", "svar": 1}
        ),
        "dicta": f"https://search.dicta.org.il/?q={quote(phrase)}",
    }


def _phrase_context(phrase: str, scope: str, book: BookInfo | None) -> Context:
    hint = hint_for(phrase)
    if hint:
        return {"phrase": phrase, "phrase_hint": hint, "scope": scope}
    result = phrase_search(phrase, scope, book)
    return {
        "phrase": phrase,
        "scope": scope,
        "scope_book": book,
        "phrase_rows": _hit_rows(result.hits),
        "phrase_total": result.total,
        "phrase_capped": result.total > MAX_HITS,
        "max_hits": MAX_HITS,
        "other_sites": _other_sites(phrase),
    }


def _direction(text: str) -> str:
    return {"he": "rtl", "en": "ltr"}.get(language_of(text), "auto")


def _said_rows(query: str) -> list[Context]:
    """Search inside the classes (G2): the classes whose transcript says every
    word, each with up to three moments that link to that second of the audio.
    Published transcripts first (and only, unless the drafts flag is on, C-3);
    among equals, Sephardic teachers first."""
    hits = search_transcripts(
        query, include_drafts=settings.TRANSCRIPT_SEARCH_DRAFTS_ENABLED
    )
    found = lessons_by_id(hit.recording_id for hit in hits)
    rows: list[tuple[tuple[bool, int], Context]] = []
    for hit in hits:
        lesson = found.get(hit.recording_id)
        if lesson is None:
            continue
        base = lesson_path(lesson)
        teacher = lesson.teacher
        rows.append(
            (
                (not hit.reviewed, programs.tradition_rank(teacher)),
                {
                    "label": lesson_label(lesson),
                    "url": base,
                    "teacher": teachers.full_name(teacher) if teacher else "",
                    "reviewed": hit.reviewed,
                    "count": hit.count,
                    "moments": [
                        {
                            "clock": clock(moment.start_ms),
                            "url": (
                                f"{base}#t={moment.start_ms // 1000}"
                                f"&r={hit.recording_id}"
                            ),
                            "text": moment.text,
                            "dir": _direction(moment.text),
                        }
                        for moment in hit.moments
                    ],
                },
            )
        )
    rows.sort(key=lambda row: row[0])
    return [row for _, row in rows]


def _page(request: HttpRequest, context: Context) -> HttpResponse:
    context["scopes"] = SCOPES
    return _noindex(
        render_page(request, "web/search/results.html", context, program=PROGRAM)
    )


def results(request: HttpRequest) -> HttpResponse:
    query = _query(request)
    context: Context = {"q": query}
    if not query:
        return _page(request, context)

    references = parse_reference(query)
    if len(references) == 1 and references[0].chapter and _is_nach(references[0].book):
        return redirect(_where(references[0])[0])
    context["references"] = _reference_cards(references)

    hebrew, other = _split(query)
    if hebrew and not references:
        books = books_named(other) if other else []
        context.update(
            _phrase_context(hebrew, "tanach", books[0] if len(books) == 1 else None)
        )
    context["classes"] = search.class_hits(query)
    if settings.TRANSCRIPT_SEARCH_ENABLED:
        context["said"] = _said_rows(query)
    if not hebrew:
        context["teachers"] = search.teacher_hits(query)
    context["nothing"] = not any(
        context.get(key)
        for key in ("references", "phrase_rows", "classes", "said", "teachers")
    )
    return _page(request, context)


def phrase(request: HttpRequest) -> HttpResponse:
    """Where "Find in Tanach" goes: the phrase, in all of Tanach or one part."""
    query = _query(request)
    scope = request.GET.get("scope", "tanach")
    if scope not in {key for key, _ in SCOPES}:
        raise Http404
    context: Context = {"q": query, "phrase_only": True}
    context.update(_phrase_context(query, scope, None) if query else {})
    return _page(request, context)


def suggest(request: HttpRequest) -> HttpResponse:
    """What the search box can offer while typing: a place, a sefer, teachers."""
    query = _query(request)
    items: list[dict[str, str]] = []
    if len(query) >= 2:
        for reference in parse_reference(query):
            url, _ = _where(reference)
            items.append({"kind": "place", "label": reference.label(), "url": url})
        if not items:
            for book in books_named(query)[:3]:
                url, _ = _where(Reference(book))
                items.append({"kind": "sefer", "label": book.english, "url": url})
        items += [
            {"kind": "teacher", "label": hit.name, "url": hit.url}
            for hit in search.teacher_hits(query)[:5]
        ]
    return _noindex(JsonResponse({"items": items}))
