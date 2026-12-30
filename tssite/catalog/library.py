"""The library: every recording, filtered by program, teacher and sefer.

One query for a page of rows (the teacher and the nodes above each recording
come with it), one for the count and one for each filter list, however many
recordings there are.
"""

from dataclasses import dataclass

from django.core.paginator import Paginator
from django.db.models import QuerySet

from tssite.catalog.catalog import RECORD_ORDERING, with_nodes
from tssite.catalog.teachers import slug_of
from tssite.core.files import cdn_url
from tssite.media.api import Recording
from tssite.people.api import Teacher, display_name

PAGE_SIZE = 50
_BOOK = "part__unit__book"
_GROUP = "part__unit__book__group"
_CORPUS = "part__unit__book__group__corpus"

# The programs, in the order the chips show them, with the corpora each covers.
PROGRAMS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "tanach",
        "Tanach Study",
        ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim"),
    ),
    ("parasha", "Parasha Study", ("torah",)),
    ("parasha-plus", "Parasha Study Plus", ("parasha",)),
    ("mishna", "Mishna Study", ("mishna",)),
    ("talmud", "Talmud Study", ("talmud",)),
)
_CORPORA = {key: corpora for key, _, corpora in PROGRAMS}


@dataclass(frozen=True)
class Filters:
    program: str = ""
    teacher: str = ""
    sefer: str = ""
    page: int = 1


@dataclass(frozen=True)
class Row:
    title: str
    program: str
    program_key: str
    """The program's key in PROGRAMS, which is also its slug in the brand's programs."""
    teacher: str
    teacher_url: str
    url: str
    audio: str
    date: str
    # The recording, for "Add to my schedule"; 0 where a schedule cannot hold it
    # (the Talmud)
    recording_id: int = 0


@dataclass(frozen=True)
class Option:
    value: str
    label: str


@dataclass(frozen=True)
class Page:
    rows: list[Row]
    total: int
    number: int
    pages: int
    teachers: list[Option]
    sefarim: list[Option]


def program_name(key: str) -> str:
    return next((name for k, name, _ in PROGRAMS if k == key), "")


def _program_of(corpus: str) -> str:
    return next((k for k, _, corpora in PROGRAMS if corpus in corpora), "")


def _base() -> QuerySet[Recording]:
    return (
        with_nodes(Recording.objects.all())
        .exclude(teacher__lname="Testing")
        .exclude(part__unit__slug="0")
    )


def _narrow(queryset: QuerySet[Recording], filters: Filters) -> QuerySet[Recording]:
    corpora = _CORPORA.get(filters.program)
    if corpora is not None:
        queryset = queryset.filter(**{f"{_CORPUS}__key__in": corpora})
    if filters.sefer:
        queryset = queryset.filter(**{f"{_BOOK}__slug": filters.sefer})
    if filters.teacher:
        ids = [t.pk for t in Teacher.objects.all() if slug_of(t) == filters.teacher]
        queryset = queryset.filter(teacher_id__in=ids)
    return queryset


def _location(recording: Recording) -> tuple[str, str]:
    """The page of a recording and its title."""
    unit = recording.part.unit
    book = unit.book
    group = book.group
    corpus = group.corpus.key
    book_title = book.title or book.slug.replace("-", " ").title()
    unit_title = unit.title or unit.slug
    part = recording.part.slug
    suffix = f"?part={part}" if part else ""
    if corpus == "torah":
        return (
            f"/parasha-study/perakim/{book.slug}/{unit.slug}/{suffix}",
            f"{book_title}: Parashat {unit_title}" + (f", part {part}" if part else ""),
        )
    if corpus == "parasha":
        return (
            f"/parasha-plus-study/sefarim/{group.slug}/{book.slug}/?part={unit.slug}",
            f"{book_title} {unit_title}",
        )
    if corpus == "mishna":
        return (
            f"/mishna-study/perek/{group.slug}/{book.slug}/{unit.slug}/{suffix}",
            f"{book_title} perek {unit_title}" + (f", mishna {part}" if part else ""),
        )
    if corpus == "talmud":
        return (
            f"/talmud-study/dapim/{group.slug}/{book.slug}/{unit.slug}/",
            f"Masechet {book_title}, daf {unit_title}",
        )
    return (
        f"/tanach-study/perakim/{book.slug}/{unit.slug}/{suffix}",
        f"{book_title} perek {unit_title}" + (f", part {part}" if part else ""),
    )


def _row(recording: Recording) -> Row:
    url, title = _location(recording)
    teacher = recording.teacher
    audio = cdn_url(recording.audio.name) if recording.audio else ""
    program = _program_of(recording.part.unit.book.group.corpus.key)
    return Row(
        title=title,
        program=program_name(program),
        program_key=program,
        teacher=display_name(teacher.title, teacher.fname, teacher.mname, teacher.lname)
        if teacher
        else "",
        teacher_url=f"/teachers/{slug_of(teacher)}/" if teacher else "",
        url=url,
        audio=audio or cdn_url(recording.audio_url),
        date=recording.date.strftime("%b %-d, %Y") if recording.date else "",
        recording_id=0
        if recording.part.unit.book.group.corpus.key == "talmud"
        else recording.pk,
    )


def library_page(filters: Filters) -> Page:
    base = _base()
    in_program = _narrow(base, Filters(program=filters.program))
    paginator = Paginator(_narrow(base, filters).order_by(*RECORD_ORDERING), PAGE_SIZE)
    page = paginator.get_page(filters.page)

    seen: dict[str, str] = {}
    for teacher in Teacher.objects.filter(
        pk__in=in_program.values("teacher_id")
    ).order_by("lname", "fname"):
        seen.setdefault(
            slug_of(teacher),
            display_name(teacher.title, teacher.fname, teacher.mname, teacher.lname),
        )
    sefarim: dict[str, str] = {}
    for slug, title in (
        in_program.order_by(f"{_CORPUS}__sequence", f"{_BOOK}__sequence")
        .values_list(f"{_BOOK}__slug", f"{_BOOK}__title")
        .distinct()
    ):
        sefarim.setdefault(slug, title or slug.replace("-", " ").title())
    return Page(
        rows=[_row(r) for r in page],
        total=paginator.count,
        number=page.number,
        pages=paginator.num_pages,
        teachers=[Option(v, k) for v, k in seen.items()],
        sefarim=[Option(v, k) for v, k in sefarim.items()],
    )


def latest(program: str) -> Row | None:
    """The program's newest dated recording (a landing page's "Latest class")."""
    newest = (
        _narrow(_base(), Filters(program=program))
        .filter(date__isnull=False)
        .order_by("-date", "-id")
        .first()
    )
    return _row(newest) if newest else None
