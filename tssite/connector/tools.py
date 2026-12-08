"""The connector's read-only tools (spec 53, J40a).

Each tool has typed input (a pydantic model, which also gives the JSON Schema
the AI tool sees) and returns plain JSON. Results list Sephardic teachers
first, carry `credit` and a tanachstudy.com `url`, and never include anything
personal. Outside text appears only as short excerpts with a link.
"""

import datetime
import zoneinfo
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from django.conf import settings
from pydantic import BaseModel, ConfigDict, Field

from tssite.ask.api import TranscriptChunk, default_retriever
from tssite.catalog.api import catalog, lessons_by_id, search
from tssite.catalog.api import programs as catalog_programs
from tssite.connector.results import Json, credit, lesson_item, plain, site_url
from tssite.content.api import summaries_for_perek
from tssite.core.paths import perek_path
from tssite.library.api import (
    BookInfo,
    books_named,
    hebrew_verses,
    perek_name,
    phrase_search,
    sefaria_url,
)
from tssite.schedules.api import (
    DayKind,
    featured_by_slug,
    get_track,
    schedule_day,
)

MAX_RESULTS = 10
EXCERPT_WINDOW_MS = 30_000


class ToolError(Exception):
    """A tool could not do what was asked; the message goes back to the AI tool."""


# Inputs ---------------------------------------------------------------------


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchInput(ToolInput):
    query: str = Field(
        default="",
        max_length=200,
        description="Words to look for in class titles, teachers, descriptions and what the teacher said (English or Hebrew).",
    )
    sefer: str = Field(
        default="",
        max_length=60,
        description="A book of Tanach, e.g. 'Shoftim', 'Judges' or 'שופטים'.",
    )
    perek: int | None = Field(
        default=None, ge=1, le=150, description="A chapter number."
    )
    teacher: str = Field(
        default="", max_length=80, description="Part of a teacher's name."
    )


class PerekInput(ToolInput):
    sefer: str = Field(
        max_length=60, description="A book of Tanach, e.g. 'Yehoshua' or 'Joshua'."
    )
    perek: int = Field(ge=1, le=150, description="The chapter number.")


ScheduleName = Literal["shnayim", "parasha", "mishna", "daf"]


class TodayInput(ToolInput):
    schedule: ScheduleName = Field(
        description="shnayim: two perakim a day of Nach (שניים ליום); parasha: the daily parasha; mishna: Mishna in a year or Mishna Yomit; daf: Daf Yomi."
    )
    date: datetime.date | None = Field(
        default=None, description="YYYY-MM-DD; today in New York if left out."
    )
    calendar: Literal["diaspora", "israel"] = Field(
        default="diaspora", description="Holiday calendar to keep."
    )


class PasukInput(ToolInput):
    phrase: str = Field(
        min_length=2,
        max_length=120,
        description="Hebrew words of a pasuk, in order (vowels optional).",
    )
    sefer: str = Field(
        default="", max_length=60, description="Only look in this book (optional)."
    )


class ExcerptInput(ToolInput):
    recording_id: int = Field(
        ge=1, description="A recording_id from another tool's result."
    )
    around_ms: int = Field(
        ge=0, description="The moment, in milliseconds from the start of the class."
    )


# Helpers --------------------------------------------------------------------


def _book(name: str) -> BookInfo:
    found = books_named(name)
    if not found:
        raise ToolError(f"'{name}' is not a book of Tanach")
    return found[0]


def _perek_items(book: BookInfo, perek: int, teacher: str = "") -> list[Json]:
    lessons = catalog.nach_perek_records(book.key, str(perek))
    if teacher:
        lessons = [
            lesson
            for lesson in lessons
            if lesson.teacher
            and teacher.lower()
            in f"{lesson.teacher.fname} {lesson.teacher.lname}".lower()
        ]
    return [lesson_item(lesson) for lesson in lessons[:MAX_RESULTS]]


# Tools ----------------------------------------------------------------------


def search_recordings(args: SearchInput) -> Json:
    if args.sefer:
        book = _book(args.sefer)
        if args.perek:
            return {"results": _perek_items(book, args.perek, args.teacher)}
        if not args.query:
            lessons = catalog.nach_sefer_records(book.key)
            return {
                "results": [lesson_item(lesson) for lesson in lessons[:MAX_RESULTS]],
                "sefer_url": site_url(catalog.sefer_path(book.key)),
            }
    if not (args.query or args.teacher):
        raise ToolError("give a query, a sefer (and perek) or a teacher")
    words = " ".join(w for w in (args.query, args.teacher) if w)
    ranked: list[tuple[int, Json]] = []
    seen: set[int] = set()
    for hit in search.class_hits(words, limit=MAX_RESULTS):
        seen.add(hit.lesson.id)
        rank = catalog_programs.tradition_rank(hit.lesson.teacher)
        ranked.append((rank, lesson_item(hit.lesson)))
    # What the teacher said (reviewed transcripts only), at the minute
    if args.query:
        passages = [
            p
            for p in default_retriever().search(args.query, MAX_RESULTS)
            if p.score >= settings.ASK_MIN_SCORE
        ]
        by_id = lessons_by_id(p.recording_id for p in passages)
        for passage in passages:
            found = by_id.get(passage.recording_id)
            if found is None or passage.recording_id in seen:
                continue
            seen.add(passage.recording_id)
            item = lesson_item(found, passage.start_ms // 1000)
            item["excerpt"] = plain(passage.text)[:300]
            item["at_seconds"] = passage.start_ms // 1000
            ranked.append((catalog_programs.tradition_rank(found.teacher), item))
    # Sephardic teachers first; the order inside each group is kept
    ranked.sort(key=lambda pair: pair[0])
    return {"results": [item for _, item in ranked[:MAX_RESULTS]]}


def get_perek(args: PerekInput) -> Json:
    book = _book(args.sefer)
    perek = str(args.perek)
    if not hebrew_verses(book.key, args.perek):
        raise ToolError(f"{book.english} has no chapter {perek}")
    result: Json = {
        "sefer": book.english,
        "sefer_he": book.hebrew,
        "perek": args.perek,
        "title_he": perek_name(book.key, perek),
        "sefaria_url": sefaria_url(book.key, perek),
        "credit": credit(),
    }
    if book.file == "torah":
        result["note"] = (
            "Tanach Study teaches the Torah by parasha; see the daily parasha "
            "(todays_learning with schedule 'parasha')."
        )
        result["url"] = site_url("/parasha-study/this-week/")
        result["recordings"] = []
        return result
    result["url"] = site_url(perek_path(book.key, perek))
    result["recordings"] = _perek_items(book, args.perek)
    summaries = [
        {
            "language": s.language,
            "text": plain(" ".join(s.paragraphs))[:1200],
            "excerpt_only": s.is_excerpt,
            "credit": s.credit_line,
            "source_url": s.source_url or None,
        }
        for s in summaries_for_perek(book.key, perek)
    ]
    if summaries:
        result["summaries"] = summaries
    return result


_FEATURED: dict[str, tuple[str, str]] = {
    # schedule name -> (featured slug, track key)
    "shnayim": ("shnayim-leyom", "shnayim"),
    "parasha": ("daily-parasha", "parasha-daily"),
    "mishna": ("mishna-5787", "mishna-yomit"),
    "daf": ("daf-yomi", "daf-yomi"),
}


def _today_in_new_york() -> datetime.date:
    return datetime.datetime.now(zoneinfo.ZoneInfo("America/New_York")).date()


def todays_learning(args: TodayInput) -> Json:
    day = args.date or _today_in_new_york()
    slug, track_key = _FEATURED[args.schedule]
    schedule = featured_by_slug(slug)
    if schedule is not None:
        plan = schedule_day(
            schedule, day, list(schedule.schedulepause_set.all()), None, args.calendar
        )
        url = site_url(f"/schedules/{slug}/")
    else:
        track = get_track(track_key)
        if track is None or track.day_plan is None:
            raise ToolError(f"the {args.schedule} schedule is not set up yet")
        plan = track.day_plan(day, args.calendar)
        url = site_url("/schedules/")
    result: Json = {
        "schedule": args.schedule,
        "date": day.isoformat(),
        "calendar": args.calendar,
        "url": url,
        "credit": credit(),
    }
    if plan.kind not in (DayKind.LEARN, DayKind.REVIEW):
        # Nothing is learned (or sent) on שבת and חג: say so, with the next day
        result["state"] = "rest" if plan.kind == DayKind.REST else plan.kind.value
        if plan.reason:
            result["reason"], result["reason_he"] = plan.reason
        if plan.next_day:
            result["next_day"] = plan.next_day.isoformat()
        result["items"] = []
        return result
    # "review": the daily parasha's Shabbat, the week's parts again
    result["state"] = plan.kind.value
    if plan.reason:
        result["reason"], result["reason_he"] = plan.reason
    if plan.note:
        result["note"] = plain(plan.note)
    lessons = lessons_by_id(i for step in plan.steps for i in step.recording_ids)
    result["items"] = [
        {
            "recordings": [
                lesson_item(lessons[i]) for i in step.recording_ids if i in lessons
            ]
        }
        for step in plan.steps
    ]
    return result


def find_pasuk(args: PasukInput) -> Json:
    book = _book(args.sefer) if args.sefer else None
    found = phrase_search(args.phrase, book=book)
    return {
        "total": found.total,
        "results": [
            {
                "ref": hit.label(),
                "ref_he": f"{hit.book.hebrew} {perek_name(hit.book.key, str(hit.chapter)).split(' ')[-1]}",
                "text_he": plain(str(hit.html)),
                # Torah perakim are taught by parasha: link the sefer's parashiyot
                "url": site_url(perek_path(hit.book.key, str(hit.chapter)))
                if hit.book.file != "torah"
                else site_url(f"/parasha-study/sefarim/{hit.book.key}/"),
                "sefaria_url": sefaria_url(hit.book.key, str(hit.chapter)),
                "credit": {
                    "text": "Sefaria (public domain text)",
                    "publisher": "Tanach Study",
                },
            }
            for hit in found.hits[:MAX_RESULTS]
        ],
    }


def get_transcript_excerpt(args: ExcerptInput) -> Json:
    start, end = args.around_ms - EXCERPT_WINDOW_MS, args.around_ms + EXCERPT_WINDOW_MS
    chunks = list(
        TranscriptChunk.objects.filter(
            recording_id=args.recording_id,
            published=True,
            end_ms__gte=start,
            start_ms__lte=end,
        ).order_by("start_ms")[:3]
    )
    lesson = lessons_by_id([args.recording_id]).get(args.recording_id)
    if not chunks or lesson is None:
        raise ToolError("no reviewed transcript for that recording and time")
    best = min(chunks, key=lambda c: abs((c.start_ms + c.end_ms) // 2 - args.around_ms))
    words = plain(best.text).split()
    # At most about 60 seconds of speech (~150 words a minute)
    item = lesson_item(lesson, best.start_ms // 1000)
    item["excerpt"] = " ".join(words[:160])
    item["start_seconds"] = best.start_ms // 1000
    item["end_seconds"] = best.end_ms // 1000
    return item


# Registry -------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    input: type[ToolInput]
    run: Callable[[ToolInput], Json]
    read_only: bool = True


def make_tool[T: ToolInput](
    name: str,
    title: str,
    description: str,
    input_model: type[T],
    run: Callable[[T], Json],
    read_only: bool = True,
) -> Tool:
    def call(args: ToolInput) -> Json:
        assert isinstance(args, input_model)
        return run(args)

    return Tool(name, title, description, input_model, call, read_only)


TOOLS: tuple[Tool, ...] = (
    make_tool(
        "search_recordings",
        "Search Tanach Study classes",
        "Search Tanach Study's free classes by words, sefer and perek, or teacher. Finds titles, teachers, descriptions and what the teacher said (with the minute). Every result links to the class on tanachstudy.com.",
        SearchInput,
        search_recordings,
    ),
    make_tool(
        "get_perek",
        "A perek and its classes",
        "One perek of Tanach: its classes (audio and YouTube links), published summaries, and links to the text.",
        PerekInput,
        get_perek,
    ),
    make_tool(
        "todays_learning",
        "Today's learning",
        "What a Tanach Study schedule has on a day: שניים ליום (two perakim of Nach a day), the daily parasha, Mishna, or Daf Yomi. On Shabbat and holidays it says it is a rest day and why.",
        TodayInput,
        todays_learning,
    ),
    make_tool(
        "find_pasuk",
        "Find a pasuk",
        "Find the pesukim of Tanach that contain these Hebrew words, in order.",
        PasukInput,
        find_pasuk,
    ),
    make_tool(
        "get_transcript_excerpt",
        "Hear what the teacher said",
        "A short excerpt (up to about a minute) of what the teacher said around a moment in a class, from reviewed transcripts only, with a link to listen from there.",
        ExcerptInput,
        get_transcript_excerpt,
    ),
)

TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


def schedule_names() -> list[str]:
    return list(_FEATURED)
