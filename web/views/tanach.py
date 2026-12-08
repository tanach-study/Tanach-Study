"""Tanach Study: the sefarim of Neviim and Ketuvim and their perakim."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import reverse
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache

from tssite.catalog.api import catalog
from tssite.content.api import (
    FurtherLink,
    OutsideLink,
    PerekPrompts,
    PerekRecap,
    book_links,
    for_perek,
    intro_for,
    outside_teachers_for_perek,
    prompts_for_perek,
    quiz_for_perek,
    recap_for_perek,
    summaries_for_perek,
)
from tssite.core.paths import perek_path
from tssite.images.api import PICTURE_SOURCES, images_for_perek, places_for_perek
from tssite.library.api import (
    BookText,
    family_chart,
    gematriya,
    hebrew_book_name,
    linear,
    perek_name,
    sefaria_book,
    sefaria_url,
    texts,
    topics_for,
)
from tssite.media.api import (
    published_dubs,
    topic_hebrew,
    videos_for_perek,
    youtube_id_of,
)
from tssite.people.api import Teacher, player_name, reader_name, teacher_slug
from web.i18n import book_name_in_language, perek_heading, sefer_heading
from web.programs import DEFAULT_PROGRAM

from . import share
from .common import Context, render_page
from .dedications import perek_lines
from .go_deeper import go_deeper_context
from .private import signed_in_user


def sefer(request: HttpRequest, sefer: str) -> HttpResponse:
    records = catalog.nach_sefer_records(sefer)
    if not records:
        raise Http404
    base = records[0]
    previous, following = catalog.neighbors(catalog.nach_sefer_order(), sefer)
    first_class: dict[str, int] = {}
    for record in records:
        first_class.setdefault(record.unit, record.id)
    intro = intro_for(sefer)
    return render_page(
        request,
        "web/tanach/sefer.html",
        {
            "sefer_title": base.section_title,
            "sponsor": base.section_sponsor,
            "teachers": catalog.teachers_of(records),
            "units": [
                # Gatsby compared the unit string to the number 0, so the
                # introduction (unit "0") is labeled "Perek 0"
                {
                    "label": f"Perek {unit}",
                    "url": perek_path(sefer, unit),
                    # progress.js-style: the signed-in learner's marks are filled in
                    # by sefer.js after the page loads, never by the server
                    "recording": recording,
                }
                for unit, recording in first_class.items()
            ],
            "intro": intro,
            "intro_links": book_links(sefer) if intro else [],
            "hebrew_title": hebrew_book_name(sefer),
            "intros_url": "/tanach-study/intros/",
            "previous_url": catalog.sefer_path(previous) if previous else None,
            "next_url": catalog.sefer_path(following) if following else None,
        },
        program=DEFAULT_PROGRAM,
    )


def _teacher_fields(teacher: Teacher | None) -> tuple[str | None, str, str]:
    if teacher is None:
        return None, "", ""
    names = (teacher.title, teacher.fname, teacher.mname, teacher.lname)
    return teacher.image_url, player_name(*names), teacher.short_bio


def _teacher_url(teacher: Teacher | None) -> str:
    """The teacher's page, where the class names them."""
    if teacher is None:
        return ""
    return f"/teachers/{teacher_slug(teacher.title, teacher.fname, teacher.mname, teacher.lname)}/"


def _outside_teachers(sefer: str, perek: str) -> list[OutsideLink]:
    """Other teachers on the perek who are not ours (off until D-25)."""
    return (
        outside_teachers_for_perek(sefer, perek)
        if settings.OUTSIDE_TEACHERS_ENABLED
        else []
    )


NACH_TEXT_FILES = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


def nach_book_text(sefer: str, division: str | None = None) -> BookText | None:
    """The sefer's Hebrew and English text (from its division's file, or found
    in any of Nach's when the division is not known)."""
    for name in (division,) if division else NACH_TEXT_FILES:
        found = texts.load_text_file("tanach", name).get(sefer)
        if found is not None:
            return found
    return None


NACH_CORPORA = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


@dataclass(frozen=True)
class Tab:
    key: str
    label: str


def _further(sefer: str, perek: str) -> list[FurtherLink]:
    return for_perek(
        sefer,
        perek,
        steinsaltz=settings.GO_FURTHER_STEINSALTZ_ENABLED,
        three_d=settings.THREE_D_ENABLED,
    )


def _tabs(
    *,
    has_text: bool,
    has_audio: bool,
    videos: Sequence[object],
    further: Sequence[object] = (),
    discuss: bool = False,
) -> list[Tab]:
    """The hub's tabs, only those with something in them. Later specs add See it
    and Go deeper by appending here and including their panel in perek.html."""
    tabs: list[Tab] = []
    if has_text:
        tabs.append(Tab("read", gettext("Read")))
    if has_audio:
        tabs.append(Tab("listen", gettext("Listen")))
    if videos:
        tabs.append(Tab("watch", gettext("Watch")))
    if discuss:
        tabs.append(Tab("discuss", gettext("Discuss")))
    if further:
        tabs.append(Tab("further", gettext("Go further")))
    return tabs


def _discussion(sefer: str, perek: str) -> PerekPrompts | None:
    """The perek's published discussion and שבת-table questions (spec 64), or
    None while DISCUSSION_ENABLED is off or there are none."""
    if not settings.DISCUSSION_ENABLED:
        return None
    found = prompts_for_perek(sefer, perek)
    return found or None


def _recap(sefer: str, perek: str) -> PerekRecap | None:
    """The perek's published 'What did I learn' recap and cards (spec 62),
    shown once the learner marks it learned; None while REVIEW_ENABLED is off.
    The same HTML for everyone: flashcards.js reveals it after the mark."""
    if not settings.REVIEW_ENABLED:
        return None
    return recap_for_perek(sefer, perek) or None


def _quiz_url(sefer: str, perek: str) -> str:
    """The perek's published quiz (spec 63), or "" while QUIZZES_ENABLED is off."""
    if not settings.QUIZZES_ENABLED:
        return ""
    found = quiz_for_perek(sefer, perek)
    return found.url if found is not None else ""


def _practice_url(sefer: str, perek: str) -> str:
    """Reading practice for this perek (Track F, spec 74; Integration 02), or ""
    while READING_PRACTICE_ENABLED is off (D-20). The link is the same for
    everyone (the page is cached); the practice page itself needs sign-in."""
    if not settings.READING_PRACTICE_ENABLED or not perek.isdigit():
        return ""
    return reverse("practice", args=[sefer, int(perek)])


def _print_url(sefer: str, perek: str) -> str:
    """The perek's printable page, once the print center is on (D-17)."""
    return f"/print/perek/{sefer}/{perek}/" if settings.PRINT_CENTER_ENABLED else ""


MARK_LETTERS = {"petucha": "פ", "setuma": "ס"}


def _text_context(book_text: BookText | None, perek: str, sefer: str) -> Context:
    """The perek's text for the page. The Hebrew is the text with טעמים and the
    paragraph marks (Miqra according to the Masorah) when the perek has it, with
    the verse count of the English; the page's script takes the טעמים or the
    vowels off when the learner asks (spec 36), so the HTML is the same for all."""
    index = texts.chapter_index(perek)
    hebrew = texts.chapter_lines(book_text, index)
    english = texts.english_chapter_lines(book_text, index)
    marks = ["none"] * len(hebrew)
    found = texts.teamim_chapter(sefer, perek)
    if found is not None and len(found[0]) == len(hebrew):
        hebrew, marks = found
    hebrew_verses, english_verses, parallel_verses = texts.verse_rows(hebrew, english)
    titles = texts.section_titles(sefer, perek)
    glosses = _linear_glosses(sefer, perek)
    verses: list[dict[str, object]] = []
    section = 0
    for i, line in enumerate(hebrew):
        starts = i == 0 or marks[i - 1] != "none" or (i + 1) in titles
        section += 1 if starts else 0
        title_en, title_he = titles.get(i + 1, ("", ""))
        verses.append(
            {
                "number": i + 1,
                "hebrew_number": gematriya(i + 1),
                "hebrew": line,
                "english": english[i] if i < len(english) else "",
                "mark": marks[i],
                "mark_letter": MARK_LETTERS.get(marks[i], ""),
                "section_start": starts,
                "section": section,
                "title_en": title_en,
                "title_he": title_he,
                # Linear English (spec 39): each word with its gloss, if there is any
                "words": linear.align(line, glosses.get(i + 1, {})) if glosses else [],
            }
        )
    return {
        "hebrew": hebrew_verses,
        "english": english_verses,
        "parallel": parallel_verses,
        "verses": verses,
        "has_titles": bool(titles),
        "linear": bool(glosses),
        "perek": perek,
        # Tap a word (spec 39): the browser asks Sefaria's lexicon, given this book
        "words_enabled": settings.WORD_MEANINGS_ENABLED,
        "lexicon_book": sefaria_book(sefer) or "",
        # Notes and highlights (spec 56): notes.js paints the learner's own after
        # the page loads; the HTML is the same for everyone
        "notes_enabled": settings.NOTES_ENABLED,
        "sefer": sefer,
    }


def _linear_glosses(sefer: str, perek: str) -> dict[int, dict[int, str]]:
    """The linear English of a perek (verse -> word index -> gloss), or {} while the
    feature is off (D-14) or the book has none."""
    if not settings.LINEAR_ENGLISH_ENABLED:
        return {}
    directory = (
        Path(settings.LINEAR_ENGLISH_DIR)
        if settings.LINEAR_ENGLISH_DIR
        else linear.DEFAULT_DIR
    )
    return linear.chapter_glosses(sefer, perek, directory)


def _text_only_perek(
    request: HttpRequest, sefer: str, perek: str, see_it: Context
) -> HttpResponse:
    """A perek with no class yet: its text, and where to hear or read more.

    Only for a real perek (one the sefer's text has); anything else is a 404.
    """
    book_text = nach_book_text(sefer)
    index = texts.chapter_index(perek)
    if book_text is None or index is None or index >= len(book_text.hebrew):
        raise Http404
    title = catalog.sefer_title(sefer) or sefer.replace("-", " ").title()
    count = len(book_text.hebrew)
    watch_cards = videos_for_perek(NACH_CORPORA, sefer, str(index + 1))
    number = index + 1
    further = _further(sefer, str(number))
    discussion = _discussion(sefer, str(number))
    return render_page(
        request,
        "web/tanach/perek.html",
        {
            "page_title": perek_heading(sefer, title, number),
            "hebrew_title": perek_name(sefer, str(number)),
            "section_label": sefer_heading(sefer, title),
            "sefer_url": catalog.sefer_path(sefer),
            "previous_url": perek_path(sefer, str(number - 1)) if number > 1 else None,
            "next_url": perek_path(sefer, str(number + 1)) if number < count else None,
            "parts": [],
            "text_only": True,
            "tabs": _tabs(
                has_text=True,
                has_audio=False,
                videos=watch_cards,
                further=further,
                discuss=discussion is not None,
            ),
            "further": further,
            "discussion": discussion,
            "quiz_url": _quiz_url(sefer, str(number)),
            "practice_url": _practice_url(sefer, str(number)),
            "people_places": topics_for(sefer, str(number)),
            "watch_cards": watch_cards,
            "videos": [],
            "summaries": summaries_for_perek(sefer, str(number)),
            "outside_teachers": _outside_teachers(sefer, str(number)),
            "sefaria_url": sefaria_url(sefer, str(number)),
            "print_url": _print_url(sefer, str(number)),
            "text": _text_context(book_text, str(number), sefer),
            **_share_context(sefer, number),
            "dedications": perek_lines(sefer, str(number)),
            **go_deeper_context(sefer, str(number)),
            **see_it,
            **_maps_context(sefer, perek),
        },
        program=DEFAULT_PROGRAM,
    )


def _share_context(sefer: str, perek: str | int) -> Context:
    """Share a pasuk or a class from a minute (spec 57): the share prefix the
    page script uses, or "" while SHARE_CARDS is off."""
    index = texts.chapter_index(perek)
    if index is None:
        return {"share_base": ""}
    return {"share_base": share.share_base(sefer, index + 1)}


def _see_it_context(
    sefer: str, perek: str, *, preview: bool, staff_bar: bool
) -> Context:
    """What the "See it" panel needs.

    The public page (`preview` False, `staff_bar` False) is built from approved
    pictures only and never looks at who is asking, so the CDN may cache it. It
    shows nothing at all until SEE_IT_ENABLED is on. The staff preview is a
    different, uncached address (`perek_preview`), and is the only place the
    pending pictures, their flags or the staff bar are ever rendered.
    """
    if not (preview or staff_bar) and not settings.SEE_IT_ENABLED:
        return {
            "see_it": [],
            "see_it_verses": [],
            "see_it_sources": (),
            "see_it_preview": False,
            "see_it_staff": None,
        }
    pictures = (
        images_for_perek(
            sefer, int(perek), preview=preview, three_d=settings.THREE_D_ENABLED
        )
        if perek.isdecimal() and len(perek) <= 3
        else []
    )
    staff = None
    if staff_bar:
        here = reverse("see-it-preview", args=[sefer, perek])
        staff = {
            "preview": preview,
            "toggle_url": here if not preview else f"{here}?public=1",
            "public_url": perek_path(sefer, perek),
            "queue_url": reverse("admin:tssite_image_review"),
            "pending": sum(1 for p in pictures if p.review_status != "approved"),
        }
    return {
        "see_it": pictures,
        # The verses that have a picture: each gets the little eye in the text
        "see_it_verses": sorted(
            {n for p in pictures if not p.model_id for n in p.verse_numbers}
        ),
        "see_it_sources": PICTURE_SOURCES if pictures else (),
        "see_it_preview": preview,
        "see_it_staff": staff,
        "see_it_book": book_name_in_language(
            sefer, catalog.sefer_title(sefer) or sefer.replace("-", " ").title()
        ),
    }


def _maps_context(sefer: str, perek: str) -> Context:
    """The map of the places in the perek and its family chart (spec 44), each off
    until its setting is on. Both come from files and the places tables, never from
    who is asking, so the page stays the same for everyone."""
    places = None
    if settings.PLACES_MAP_ENABLED and perek.isdecimal() and len(perek) <= 3:
        places = places_for_perek(sefer, int(perek))
    chart = family_chart(sefer, perek) if settings.FAMILY_CHARTS_ENABLED else None
    return {"perek_places": places, "family_chart": chart}


def perek(request: HttpRequest, sefer: str, perek: str) -> HttpResponse:
    """The public perek page (cached by the CDN; the same for every visitor)."""
    return _perek_page(request, sefer, perek, preview=False, staff_bar=False)


@never_cache
def perek_preview(request: HttpRequest, sefer: str, perek: str) -> HttpResponse:
    """The perek page as staff see it, with the pictures still waiting for review.

    Under /admin/ and never cached. `?public=1` shows the page as visitors will
    see it, so a reviewer can flip between the two.
    """
    user = signed_in_user(request)
    if user is None or not user.is_staff:
        return redirect_to_login(request.get_full_path(), "/admin/login/")
    public_only = request.GET.get("public") == "1"
    return _perek_page(request, sefer, perek, preview=not public_only, staff_bar=True)


def _perek_page(
    request: HttpRequest, sefer: str, perek: str, *, preview: bool, staff_bar: bool
) -> HttpResponse:
    see_it = _see_it_context(sefer, perek, preview=preview, staff_bar=staff_bar)
    records = catalog.nach_perek_records(sefer, perek)
    if not records:
        return _text_only_perek(request, sefer, perek, see_it)
    selected = records[0]

    title = (
        selected.section_title
        or catalog.sefer_title(sefer)
        or sefer.replace("-", " ").title()
    )
    section_label = sefer_heading(sefer, title)

    many = len(records) > 1
    # AI-dubbed versions (spec 79; only published ones, only while DUBBING_ENABLED)
    dubs = published_dubs([r.id for r in records]) if settings.DUBBING_ENABLED else {}
    parts = []
    for i, record in enumerate(records):
        image, teacher, bio = _teacher_fields(record.teacher)
        teamim = [
            {
                "name": reader_name(
                    item.reader.title,
                    item.reader.fname,
                    item.reader.mname,
                    item.reader.lname,
                ),
                "src": item.audio_src,
                "state": item.audio_state,
                "id": item.id,
            }
            for item in record.teamim
            if item.reader is not None
        ]
        parts.append(
            {
                "index": i,
                "label": (
                    gettext("Part %(part)s") % {"part": (record.part or "").upper()}
                    if many
                    else ""
                ),
                # ?part=b on the page's address picks this part (perek.js)
                "part": record.part or "",
                "title": record.unit_title,
                "image": image,
                "teacher": teacher,
                "teacher_url": _teacher_url(record.teacher),
                "description": record.description,
                "topics": [(tag, topic_hebrew(tag)) for tag in record.topics],
                "bio": bio,
                "audio": record.audio_src,
                "audio_state": record.audio_state,
                "recording_id": record.id,
                "video_url": record.video_url or "",
                "teamim": teamim,
                "dubs": dubs.get(record.id, []),
            }
        )

    watch_cards = videos_for_perek((selected.division,), sefer, perek)
    shown = {card.youtube_id for card in watch_cards}
    links = [
        p
        for p in parts
        if p["video_url"] and youtube_id_of(str(p["video_url"])) not in shown
    ]

    text = _text_context(nach_book_text(sefer, selected.division), perek, sefer)

    previous_url, next_url = catalog.perek_links(sefer, perek)
    further = _further(sefer, perek)
    discussion = _discussion(sefer, perek)
    recap = _recap(sefer, perek) if parts else None
    return render_page(
        request,
        "web/tanach/perek.html",
        {
            "page_title": perek_heading(sefer, title, perek),
            "hebrew_title": perek_name(sefer, perek),
            **_share_context(sefer, perek),
            "section_label": section_label,
            "sefer_url": catalog.sefer_path(sefer),
            "previous_url": previous_url,
            "next_url": next_url,
            "parts": parts,
            "tabs": _tabs(
                has_text=bool(text["hebrew"]),
                has_audio=bool(parts),
                videos=[*watch_cards, *links],
                further=further,
                discuss=discussion is not None,
            ),
            "further": further,
            "discussion": discussion,
            "recap": recap,
            "quiz_url": _quiz_url(sefer, perek),
            "practice_url": _practice_url(sefer, perek),
            "people_places": topics_for(sefer, perek),
            # Confirmed videos play in the page (a lite embed); a recording's own
            # YouTube link that is not among them stays a plain link
            "watch_cards": watch_cards,
            "videos": links,
            "text": text,
            # Published summaries only, the same for everyone (this page is cached
            # for PAGE_CACHE_SECONDS, so a new one shows up within that time)
            "summaries": summaries_for_perek(sefer, perek),
            "outside_teachers": _outside_teachers(sefer, perek),
            "sefaria_url": sefaria_url(sefer, perek),
            "print_url": _print_url(sefer, perek),
            # Keep listening with טעמים from here (spec 35)
            "dedications": perek_lines(sefer, perek),
            **go_deeper_context(sefer, perek),
            "continuous_url": (
                f"/tanach-study/teamim/?scope=all&start={sefer}/{perek}"
                if any(p["teamim"] for p in parts)
                else ""
            ),
            **see_it,
            **_maps_context(sefer, perek),
        },
        program=DEFAULT_PROGRAM,
    )
