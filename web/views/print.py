"""The print center: a perek on one sheet, and the week's packet (spec 23).

These are plain HTML pages made for the browser's Print (or Save as PDF); a PDF
engine on the server is out of scope. Every Name of God in them goes through
`print_safe` (שמות הקודש, so the paper needs no גניזה); the screen pages never
do. All three routes are a 404 while PRINT_CENTER_ENABLED is off, because the
substitution table waits for a rav's approval (decision D-17).

* /print/perek/<sefer>/<perek>/    one perek of Nach (cached like the perek page)
* /print/week/?schedule=<slug>&week=<YYYY-MM-DD>   a featured schedule's week
* /accounts/print/week/             the learner's own schedules' week (private)

A week is Sunday to Friday in the learner's (or schedule's) own time zone.
"""

import datetime
import math
from dataclasses import dataclass, field
from itertools import zip_longest

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.safestring import SafeString

from tssite.catalog.api import catalog, lessons_by_id
from tssite.content.api import intro_for, summaries_for_perek, table_questions
from tssite.library.api import (
    gematriya,
    hebrew_book_name,
    mam,
    perek_name,
    print_safe,
    print_safe_english,
    texts,
)
from tssite.progress.api import (
    HighlightView,
    book_for,
    by_verse,
    highlights_for,
    marked_words,
    notes_for,
)
from tssite.schedules.api import (
    DayKind,
    Schedule,
    active_schedules_for,
    featured_by_slug,
    hebrew_date,
    local_today,
    schedule_day,
    track_of,
    week_for,
)
from web.qr import qr_svg

from .common import Context
from .learner import active_schedule, learner_settings, long_day
from .private import signed_in_user
from .tanach import NACH_CORPORA, nach_book_text

FOOTER_EN = "Contains words of Torah: please treat with respect"
FOOTER_HE = "דף זה כולל דברי תורה: נא לנהוג בו בכבוד"

# What fits on one sheet: the Hebrew size is the largest of these at which the
# perek's text fits one Letter or A4 page, from the characters per line and the
# lines per page (calibrated against Chrome's print-to-PDF; the browser has the
# last word).
SIZES_PT = (11.0, 10.5, 10.0, 9.5, 9.0, 8.5, 8.0, 7.5)
MODES = ("both", "he", "en")
PAGE_PT = 760.0  # the room for verses on one sheet, as fitted to Chrome's output
HE_COLUMN_PT = 243.0  # Hebrew beside English
EN_COLUMN_PT = 263.0
FLOW_COLUMN_PT = 250.0  # one language: two flowing columns
HE_EM = 0.34  # average width of a Hebrew character (with its vowels), in em
EN_EM = 0.46
EN_SCALE = 0.9  # English beside Hebrew is set a little smaller
LINE_HEIGHT = 1.2
ROW_GAP_PT = 2.0


@dataclass(frozen=True)
class Fit:
    pt: float
    pages: int


def _height(rows: list[tuple[str, str]], size: float, mode: str) -> float:
    """How tall the verses are at this Hebrew size, in points."""
    if mode == "both":
        total = 0.0
        for hebrew, english in rows:
            hebrew_lines = math.ceil(len(hebrew) * size * HE_EM / HE_COLUMN_PT)
            english_lines = math.ceil(
                len(english) * size * EN_SCALE * EN_EM / EN_COLUMN_PT
            )
            line = size * LINE_HEIGHT
            total += max(hebrew_lines * line, english_lines * line * EN_SCALE, line)
            total += ROW_GAP_PT
        return total
    em = HE_EM if mode == "he" else EN_EM
    lines = sum(
        max(
            1,
            math.ceil(
                len(hebrew if mode == "he" else english) * size * em / FLOW_COLUMN_PT
            ),
        )
        for hebrew, english in rows
    )
    # two columns share the lines (a verse stays whole, so allow two lines of slack)
    return (lines / 2 + 2) * size * LINE_HEIGHT + len(rows) * ROW_GAP_PT / 2


def fit_size(rows: list[tuple[str, str]], mode: str = "both") -> Fit:
    """The largest type size at which the perek fits one page, else the largest
    that fits two (the page then says so), else the smallest, three or more."""
    for pages, sizes in ((1, SIZES_PT), (2, SIZES_PT[2:5])):
        for size in sizes:
            if _height(rows, size, mode) <= PAGE_PT * pages:
                return Fit(size, pages)
    return Fit(SIZES_PT[-1], 3)


@dataclass(frozen=True)
class Verse:
    number: int
    hebrew_number: str
    hebrew: str
    english: str


@dataclass(frozen=True)
class Sheet:
    """One perek as it prints."""

    sefer: str
    perek: str
    title: str
    hebrew_title: str
    verses: list[Verse]
    fit: Fit
    mode: str = "both"
    summaries: list[Context] = field(default_factory=list)


def _enabled() -> None:
    if not settings.PRINT_CENTER_ENABLED:
        raise Http404


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock for this page only)."""
    return timezone.now()


def build_sheet(
    sefer: str, perek: str, division: str | None = None, mode: str = "both"
) -> Sheet | None:
    """The perek's text for print (Names changed), or None if there is none."""
    book_text = nach_book_text(sefer, division)
    index = texts.chapter_index(perek)
    hebrew = texts.chapter_lines(book_text, index)
    if not hebrew:
        return None
    english = texts.english_chapter_lines(book_text, index)
    verses = [
        Verse(
            number=i + 1,
            hebrew_number=gematriya(i + 1),
            hebrew=print_safe(h or ""),
            english=print_safe_english(e or ""),
        )
        for i, (h, e) in enumerate(zip_longest(hebrew, english))
    ]
    title = catalog.sefer_title(sefer) or sefer.replace("-", " ").title()
    summaries: list[Context] = []
    for summary in summaries_for_perek(sefer, perek):
        clean = print_safe if summary.direction == "rtl" else print_safe_english
        summaries.append(
            {
                "paragraphs": [clean(p) for p in summary.paragraphs],
                "direction": summary.direction,
                "credit_line": summary.credit_line,
            }
        )
    return Sheet(
        sefer=sefer,
        perek=perek,
        title=f"{title} {perek}",
        hebrew_title=perek_name(sefer, perek),
        verses=verses,
        fit=fit_size([(v.hebrew, v.english) for v in verses], mode),
        mode=mode,
        summaries=summaries,
    )


def _sheet_context(sheet: Sheet) -> Context:
    return {
        "sheet": sheet,
        "pt": f"{sheet.fit.pt:g}",
        "pages": sheet.fit.pages,
        "mode": sheet.mode,
    }


def _mode(request: HttpRequest) -> str:
    """Hebrew with English (default), Hebrew only or English only: ?text=he"""
    chosen = request.GET.get("text", "both")
    return chosen if chosen in MODES else "both"


def perek(request: HttpRequest, sefer: str, perek: str) -> HttpResponse:
    _enabled()
    mode = _mode(request)
    sheet = build_sheet(sefer, perek, mode=mode)
    if sheet is None:
        raise Http404
    context = _sheet_context(sheet)
    context.update(
        {
            "page_title": f"Print {sheet.title}",
            "sheets": [context],
            "footer_en": FOOTER_EN,
            "footer_he": FOOTER_HE,
            "back_url": f"/tanach-study/perakim/{sefer}/{perek}/",
            "mode": mode,
            "modes": _modes(request.path, mode, ""),
        }
    )
    return render(request, "web/print/perek.html", context)


@dataclass(frozen=True)
class SeferPage:
    """One perek's page in the sefer packet: its summaries, and where to hear it
    (the address, and a QR code of it for the printed page)."""

    perek: int
    hebrew: str
    address: str
    qr: SafeString
    summaries: list[Context]


def sefer(request: HttpRequest, sefer: str) -> HttpResponse:
    """A whole sefer's summaries as one packet: a cover, the introduction, then a
    page for each perek (its summaries, its address and a QR code of it that
    opens the perek's page). Browser Print makes the PDF."""
    _enabled()
    book_text = nach_book_text(sefer)
    if book_text is None or not book_text.hebrew:
        raise Http404
    title = catalog.sefer_title(sefer) or sefer.replace("-", " ").title()
    intro = intro_for(sefer)
    clean = (
        print_safe_english if intro is None or intro.direction == "ltr" else print_safe
    )
    intro_context: Context | None = None
    if intro is not None:
        intro_context = {
            "direction": intro.direction,
            "summary": clean(intro.summary) if intro.summary else "",
            "paragraphs": [clean(p) for p in intro.paragraphs],
            "timeline": [(clean(a), clean(b)) for a, b in intro.timeline],
            "people": [(clean(a), clean(b)) for a, b in intro.people],
        }
    host = request.build_absolute_uri("/").rstrip("/")
    pages = []
    for number in range(1, len(book_text.hebrew) + 1):
        summaries: list[Context] = []
        for summary in summaries_for_perek(sefer, str(number)):
            clean_one = print_safe if summary.direction == "rtl" else print_safe_english
            summaries.append(
                {
                    "paragraphs": [clean_one(p) for p in summary.paragraphs],
                    "direction": summary.direction,
                    "credit_line": summary.credit_line,
                }
            )
        address = f"{host}/tanach-study/perakim/{sefer}/{number}/"
        pages.append(
            SeferPage(
                perek=number,
                hebrew=perek_name(sefer, str(number)),
                address=address,
                qr=qr_svg(address, f"QR code: {title} {number}"),
                summaries=summaries,
            )
        )
    context: Context = {
        "page_title": f"Print {title}: summaries",
        "title": title,
        "hebrew_title": hebrew_book_name(sefer),
        "intro": intro_context,
        "pages": pages,
        "with_summaries": sum(1 for page in pages if page.summaries),
        "footer_en": FOOTER_EN,
        "footer_he": FOOTER_HE,
        "back_url": catalog.sefer_path(sefer),
        "modes": [],
    }
    return render(request, "web/print/sefer.html", context)


def _modes(path: str, mode: str, query: str) -> list[Context]:
    """The links that switch between Hebrew with English, Hebrew only and English only."""
    labels = {"both": "Hebrew and English", "he": "Hebrew only", "en": "English only"}
    joiner = "&" if query else ""
    return [
        {
            "label": labels[m],
            "url": f"{path}?{query}{joiner}text={m}",
            "current": m == mode,
        }
        for m in MODES
    ]


@dataclass
class PacketDay:
    label: str
    hebrew_date: str
    text: str
    kind: str


def _week_start(day: datetime.date) -> datetime.date:
    """The Sunday on or before `day`."""
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def _parse_week(raw: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def _packet(
    schedules: list[tuple[Schedule, str]], first_day: datetime.date, mode: str = "both"
) -> Context:
    """The cover and the sheets for a week (Sunday `first_day` to Friday) of the
    schedules, each with the calendar it is kept by."""
    days: list[PacketDay] = []
    sheets: list[Context] = []
    skipped: list[str] = []
    seen: set[tuple[str, str]] = set()
    unit_ids: list[int] = []
    calendar = schedules[0][1] if schedules else "diaspora"
    for offset in range(6):
        day = first_day + datetime.timedelta(days=offset)
        lines: list[str] = []
        kind = "learn"
        for schedule, kept_by in schedules:
            track = track_of(schedule.track)
            pauses = list(schedule.schedulepause_set.all())
            units = None if track.calendar_driven else track.units()
            plan = schedule_day(schedule, day, pauses, units, kept_by)
            if plan.kind == DayKind.REST and plan.reason:
                lines.append(f"No class: {plan.reason[0]}")
                kind = "rest"
                continue
            if plan.kind != DayKind.LEARN:
                continue
            by_id = lessons_by_id(
                s.recording_ids[0] for s in plan.steps if s.recording_ids
            )
            for step in plan.steps:
                unit_ids.append(step.unit_id)
                lesson = (
                    by_id.get(step.recording_ids[0]) if step.recording_ids else None
                )
                if lesson is None:
                    continue
                label = f"{lesson.section_title or lesson.section} {lesson.unit}"
                lines.append(label)
                key = (lesson.section, lesson.unit)
                if key in seen:
                    continue
                seen.add(key)
                sheet = (
                    build_sheet(lesson.section, lesson.unit, lesson.division, mode)
                    if lesson.division in NACH_CORPORA
                    else None
                )
                if sheet is None:
                    skipped.append(label)
                else:
                    sheets.append(_sheet_context(sheet))
        days.append(
            PacketDay(
                label=long_day(day),
                hebrew_date=hebrew_date(day),
                text=" · ".join(dict.fromkeys(lines)) or "No class",
                kind=kind if lines else "none",
            )
        )
    shabbat = first_day + datetime.timedelta(days=6)
    reading = week_for(shabbat, calendar)
    haftara = ""
    if reading is not None:
        parts = [reading.haftara_sephardi, reading.haftara_ashkenazi]
        # Sephardic reading first; the Ashkenazi one only when it differs
        haftara = " · ".join(dict.fromkeys(p for p in parts if p))
    return {
        "first": long_day(first_day),
        "last": long_day(first_day + datetime.timedelta(days=5)),
        "first_he": hebrew_date(first_day),
        "parasha_en": reading.name_en if reading else "",
        "parasha_he": reading.name_he if reading else "",
        "haftara": haftara,
        "days": days,
        "sheets": sheets,
        "skipped": skipped,
        "table": _table_page(reading.parashot if reading else [], unit_ids),
        "footer_en": FOOTER_EN,
        "footer_he": FOOTER_HE,
    }


def _table_page(parashot: list[tuple[str, str]], unit_ids: list[int]) -> list[Context]:
    """The last page of the week's packet: published family questions for the
    שבת table (spec 64), each answer printed upside down at the foot of the
    page. Empty while DISCUSSION_ENABLED is off. Names go through print_safe."""
    if not settings.DISCUSSION_ENABLED:
        return []
    return [
        {
            "text_en": print_safe_english(q.text_en),
            "text_he": print_safe(q.text_he),
            "answer_en": print_safe_english(q.answer_en),
            "answer_he": print_safe(q.answer_he),
        }
        for q in table_questions([slug for _sefer, slug in parashot], unit_ids)
    ]


def featured_week(request: HttpRequest) -> HttpResponse:
    _enabled()
    schedule = featured_by_slug(request.GET.get("schedule", ""))
    if schedule is None:
        raise Http404
    today = local_today(schedule.timezone, _now())
    chosen = _parse_week(request.GET.get("week", ""))
    if request.GET.get("week") and chosen is None:
        raise Http404
    first = _week_start(chosen or today)
    mode = _mode(request)
    context = _packet([(schedule, schedule.calendar)], first, mode)
    query = f"schedule={schedule.slug}" + (f"&week={first.isoformat()}")
    context.update(
        {
            "modes": _modes(request.path, mode, query),
            "page_title": f"Print the week: {schedule.name}",
            "heading": schedule.name,
            "back_url": f"/schedules/{schedule.slug}/",
        }
    )
    return render(request, "web/print/week.html", context)


@login_required
def my_week(request: HttpRequest) -> HttpResponse:
    _enabled()
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    learner = learner_settings(user)
    owned = active_schedule(user)
    kept = active_schedules_for(user, owned)
    zone = owned.timezone if owned else learner.timezone
    today = local_today(zone, _now())
    chosen = _parse_week(request.GET.get("week", ""))
    if request.GET.get("week") and chosen is None:
        raise Http404
    first = _week_start(chosen or today)
    mode = _mode(request)
    context = _packet(
        [
            (k.schedule, learner.calendar if k.followed else k.schedule.calendar)
            for k in kept
        ],
        first,
        mode,
    )
    context.update(
        {
            "modes": _modes(request.path, mode, f"week={first.isoformat()}"),
            "page_title": "Print my week",
            "heading": "My week",
            "back_url": "/accounts/schedule/",
            "empty": not kept,
        }
    )
    return render(request, "web/print/week.html", context)


@dataclass(frozen=True)
class NotedVerse:
    number: int
    hebrew_number: str
    words: list[tuple[str, str]]
    english: str
    notes: list[str]
    highlighted: bool


@login_required
def my_notes(request: HttpRequest, sefer: str, perek: str) -> HttpResponse:
    """/accounts/print/notes/<sefer>/<perek>/: the perek with the learner's own
    highlights and notes in the margin (spec 56). The Tanach text goes through
    `print_safe` like every print page; the learner's note text prints as they
    wrote it. Needs NOTES_ENABLED and the print center (D-17)."""
    _enabled()
    if not settings.NOTES_ENABLED:
        raise Http404
    user = signed_in_user(request)
    if user is None:
        raise PermissionDenied
    book = book_for(sefer)
    sheet = build_sheet(sefer, perek) if perek.isdecimal() else None
    if book is None or sheet is None:
        raise Http404
    chapter = int(perek)
    screen = _screen_hebrew(sefer, perek, len(sheet.verses))
    notes = by_verse(notes_for(user, book, chapter))
    marks: dict[int, list[HighlightView]] = {}
    for mark in highlights_for(user, book, chapter):
        marks.setdefault(mark.verse, []).append(mark)
    verses = [
        NotedVerse(
            number=v.number,
            hebrew_number=v.hebrew_number,
            words=marked_words(
                screen[v.number - 1] if screen else v.hebrew, marks.get(v.number, [])
            ),
            english=v.english,
            notes=[
                f"{_range(n.verse_start, n.verse_end)} {n.body}".strip()
                for n in notes.get(v.number, [])
                if n.body.strip()
            ],
            highlighted=v.number in marks,
        )
        for v in sheet.verses
    ]
    context: Context = {
        "page_title": f"Print my notes: {sheet.title}",
        "sheet": sheet,
        "verses": verses,
        "note_count": sum(len(v.notes) for v in verses),
        "footer_en": FOOTER_EN,
        "footer_he": FOOTER_HE,
        "back_url": "/accounts/notes/all/",
        "modes": [],
    }
    return render(request, "web/print/my_notes.html", context)


def _screen_hebrew(sefer: str, perek: str, count: int) -> list[str]:
    """The perek's Hebrew as the perek page shows it (Miqra according to the
    Masorah, with the טעמים taken off, the Names changed), so the word indexes
    notes.js saved mark the same words here. Empty if the page uses the plain
    text too."""
    found = texts.teamim_chapter(sefer, perek)
    if found is None or len(found[0]) != count:
        return []
    return [print_safe(mam.strip_teamim(line)) for line in found[0]]


def _range(start: int, end: int) -> str:
    return f"{start}–{end}:" if start != end else f"{start}:"
