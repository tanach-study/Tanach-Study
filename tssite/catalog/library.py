"""The library: every recording, filtered by program, teacher and sefer.

One query for the page of rows (with the teacher, the nodes above the recording
and whether it has a video or a teamim reading, all fetched together), one for
the count, and a few for the filter lists, however many rows there are.
"""

from dataclasses import dataclass

from django.core.paginator import Paginator
from django.db.models import (
    Case,
    Count,
    Exists,
    F,
    IntegerField,
    OuterRef,
    Q,
    QuerySet,
    Value,
    When,
)
from django.db.models.expressions import OrderBy

from tssite.catalog import teachers
from tssite.catalog.catalog import (
    NACH_DIVISIONS,
    RECORD_ORDERING,
    TALMUD,
    with_nodes,
)
from tssite.catalog.search import tradition_rank
from tssite.core.files import cdn_url, file_url
from tssite.library.api import hebrew_book_name, perek_name
from tssite.media.api import Recording, TeamimReading, VideoLink
from tssite.people.api import Teacher

PAGE_SIZE = 50
_BOOK = "part__unit__book"
_CORPUS = "part__unit__book__group__corpus"
_UNIT = "part__unit"

# (key, the corpora it covers); keys are the track programs (tssite.schedules)
PROGRAM_CORPORA: dict[str, tuple[str, ...]] = {
    "tanach": NACH_DIVISIONS,
    "tehillim": ("ketuvim",),
    "parasha": ("torah",),
    "parasha-plus": ("parasha",),
    "mishna": ("mishna",),
    "talmud": (TALMUD,),
}
SORTS = ("site", "newest")


@dataclass(frozen=True)
class Filters:
    program: str = ""
    teacher: str = ""
    sefer: str = ""
    video: bool = False
    teamim: bool = False
    sort: str = "site"
    page: int = 1


@dataclass(frozen=True)
class Row:
    id: int
    title: str
    hebrew: str
    sefer_title: str
    sefer_slug: str
    teacher: str
    teacher_url: str
    url: str
    audio: str
    duration: str
    watch: bool
    teamim: bool
    snippet: str
    program: str


@dataclass(frozen=True)
class Option:
    value: str
    label: str
    hebrew: str = ""


@dataclass(frozen=True)
class Page:
    rows: list[Row]
    total: int
    number: int
    pages: int
    teachers: list[Option]
    sefarim: list[Option]
    programs: list[Option]


def duration_text(seconds: int | None) -> str:
    if not seconds:
        return ""
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} hr {minutes} min" if minutes else f"{hours} hr"


def _program_of(corpus: str, book: str) -> str:
    if corpus == "ketuvim" and book == "tehillim":
        return "tehillim"
    for key, corpora in PROGRAM_CORPORA.items():
        if corpus in corpora and key != "tehillim":
            return key
    return ""


def _in_program(queryset: QuerySet[Recording], program: str) -> QuerySet[Recording]:
    corpora = PROGRAM_CORPORA.get(program)
    if corpora is None:
        return queryset
    queryset = queryset.filter(**{f"{_CORPUS}__key__in": corpora})
    if program == "tehillim":
        return queryset.filter(**{f"{_BOOK}__slug": "tehillim"})
    if program == "tanach":
        return queryset.exclude(**{f"{_BOOK}__slug": "tehillim"})
    return queryset


def _teacher_ids(slug: str) -> list[int]:
    """Every teacher row of the person this slug names (a person can have two)."""
    return [t.pk for t in Teacher.objects.all() if teachers.slug_of(t) == slug]


def _video_exists() -> Exists:
    return Exists(
        VideoLink.objects.filter(
            unit_id=OuterRef("part__unit_id"),
            status=VideoLink.Status.CONFIRMED,
            video__embeddable=True,
        )
    )


def _teamim_exists() -> Exists:
    return Exists(TeamimReading.objects.filter(recording=OuterRef("pk")))


def _base() -> QuerySet[Recording]:
    return (
        with_nodes(Recording.objects.all())
        .exclude(teacher__lname="Testing")
        .exclude(**{f"{_UNIT}__slug": "0"})
        .annotate(
            has_video=_video_exists(),
            has_teamim=_teamim_exists(),
            tradition_order=Case(
                When(teacher__tradition=Teacher.Tradition.SEPHARDIC, then=Value(0)),
                When(teacher__tradition=Teacher.Tradition.UNSPECIFIED, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            ),
        )
    )


def _ordering(sort: str) -> list[str | OrderBy]:
    if sort == "newest":
        # recordings with no date last (PostgreSQL puts NULLs first when descending)
        return [F("date").desc(nulls_last=True), "-id"]
    ordering: list[str | OrderBy] = list(RECORD_ORDERING)
    # Sephardic teachers first within a sefer (after the perek, so every
    # perek still reads in order)
    at = ordering.index(f"{_UNIT}__sequence") + 1
    ordering.insert(at, "tradition_order")
    return ordering


def _row(recording: Recording) -> Row:
    part = recording.part
    unit = part.unit
    book = unit.book
    corpus = book.group.corpus.key
    program = _program_of(corpus, book.slug)
    sefer_title = book.title or book.slug.replace("-", " ").title()
    teacher = recording.teacher
    audio = file_url(recording.audio) or cdn_url(recording.audio_url) or ""
    hebrew = ""
    if corpus == TALMUD:
        title = f"{sefer_title} {unit.slug}"
        url = f"/talmud-study/dapim/{book.group.slug}/{book.slug}/{unit.slug}/"
    elif corpus == "torah":
        title = unit.title or unit.slug.replace("_", " ").title()
        if part.slug:
            title += f", part {part.slug}"
        url = f"/parasha-study/perakim/{book.slug}/{unit.slug}/"
    elif corpus == "parasha":
        title = f"{sefer_title}: {unit.title or unit.slug}"
        url = f"/parasha-plus-study/sefarim/{book.group.slug}/{book.slug}/"
    elif corpus == "mishna":
        title = f"{sefer_title} {unit.slug}"
        if part.slug.isdigit():
            title += f":{part.slug}"
        url = f"/mishna-study/{book.group.slug}/{book.slug}/{unit.slug}/"
    else:
        title = f"{sefer_title} {unit.slug}"
        hebrew = perek_name(book.slug, unit.slug)
        url = f"/tanach-study/perakim/{book.slug}/{unit.slug}/"
    return Row(
        id=recording.pk,
        title=title,
        hebrew=hebrew,
        sefer_title=sefer_title,
        sefer_slug=book.slug,
        teacher=teachers.full_name(teacher) if teacher else "",
        teacher_url=f"/teachers/{teachers.slug_of(teacher)}/" if teacher else "",
        url=url,
        audio=audio,
        duration=duration_text(recording.duration_seconds),
        watch=bool(getattr(recording, "has_video", False) or recording.video_url),
        teamim=bool(getattr(recording, "has_teamim", False)),
        snippet=" ".join(recording.description.split())[:160],
        program=program,
    )


def _teacher_options(queryset: QuerySet[Recording]) -> list[Option]:
    people = Teacher.objects.filter(pk__in=queryset.values("teacher_id")).exclude(
        lname="Testing"
    )
    seen: dict[str, Teacher] = {}
    for teacher in people:
        seen.setdefault(teachers.slug_of(teacher), teacher)
    ordered = sorted(
        seen.items(),
        key=lambda item: (tradition_rank(item[1]), item[1].lname, item[1].fname),
    )
    return [Option(slug, teachers.list_name(t)) for slug, t in ordered]


def _sefer_options(queryset: QuerySet[Recording]) -> list[Option]:
    rows = (
        queryset.order_by()
        .values(f"{_BOOK}__slug", f"{_BOOK}__title", f"{_BOOK}__sequence")
        .annotate(n=Count("id"))
        .order_by(f"{_BOOK}__sequence", f"{_BOOK}__slug")
    )
    found: dict[str, Option] = {}
    for row in rows:
        slug = row[f"{_BOOK}__slug"]
        title = row[f"{_BOOK}__title"] or slug.replace("-", " ").title()
        found.setdefault(slug, Option(slug, title, hebrew_book_name(slug)))
    return list(found.values())


def browse(filters: Filters) -> Page:
    """One page of the library: rows, how many there are, and the lists the
    filters offer (teachers and sefarim of the chosen program)."""
    everything = _base()
    in_program = _in_program(everything, filters.program)
    rows = in_program
    if filters.teacher:
        rows = rows.filter(teacher_id__in=_teacher_ids(filters.teacher))
    if filters.sefer:
        rows = rows.filter(**{f"{_BOOK}__slug": filters.sefer})
    if filters.video:
        rows = rows.filter(
            _video_exists() | (Q(video_url__isnull=False) & ~Q(video_url=""))
        )
    if filters.teamim:
        rows = rows.filter(_teamim_exists())
    paginator = Paginator(rows.order_by(*_ordering(filters.sort)), PAGE_SIZE)
    page = paginator.get_page(filters.page)
    return Page(
        rows=[_row(recording) for recording in page.object_list],
        total=paginator.count,
        number=page.number,
        pages=paginator.num_pages,
        teachers=_teacher_options(in_program),
        sefarim=_sefer_options(in_program),
        programs=_program_options(everything),
    )


def _program_options(queryset: QuerySet[Recording]) -> list[Option]:
    present = set(
        queryset.order_by().values_list(f"{_CORPUS}__key", f"{_BOOK}__slug").distinct()
    )
    keys: list[str] = []
    for corpus, book in present:
        program = _program_of(corpus, book)
        if program and program not in keys:
            keys.append(program)
    return [Option(key, key) for key in PROGRAM_CORPORA if key in keys]
