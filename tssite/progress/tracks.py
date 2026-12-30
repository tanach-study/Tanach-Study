"""Own-pace tracks: a sefer, a masechet of Mishna or a run of dapim, learned in
order at the learner's own pace.

A track has no dates. Its classes are the units (perakim, parashot, dapim) of the
book that have a recording, in order. A class counts as learned when the learner
marked that unit learned (`UnitCompletion`) since the track started, so "Mark
learned" anywhere on the site moves every track that holds the unit. The next
class is the first one not learned yet.
"""

import datetime
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db import transaction

from tssite.catalog.api import mishna, talmud, torah
from tssite.library.api import Book, Unit
from tssite.media.api import Recording
from tssite.progress.models import OwnPaceTrack, UnitCompletion
from tssite.progress.services import mark_learned

# The corpora a learner can learn at their own pace, in the order the form lists
# them, with the word for one class of each
CORPORA: tuple[tuple[str, str, str], ...] = (
    ("torah", "Torah", "Parasha"),
    ("neviim_rishonim", "Neviim Rishonim", "Perek"),
    ("neviim_aharonim", "Neviim Aharonim", "Perek"),
    ("tere_assar", "Trei Asar", "Perek"),
    ("ketuvim", "Ketuvim", "Perek"),
    ("mishna", "Mishna", "Perek"),
    ("talmud", "Talmud Bavli", "Daf"),
)
_CLASS_WORD = {key: word for key, _, word in CORPORA}
# Recordings by this teacher are test classes, which the pages leave out
_TEST_TEACHER = "Testing"
# The most tracks one learner may have going at once
MAX_TRACKS = 20


@dataclass(frozen=True)
class TrackClass:
    """One class of a track: a unit, the page it is learned on, and the
    recording that "Mark learned" records."""

    unit_id: int
    label: str
    url: str
    recording_id: int


@dataclass(frozen=True)
class TrackState:
    id: int
    title: str
    corpus: str
    learned: int
    total: int
    next: TrackClass | None
    started_at: datetime.datetime
    finished_at: datetime.datetime | None

    @property
    def percent(self) -> int:
        return self.learned * 100 // self.total if self.total else 0

    @property
    def done(self) -> bool:
        return self.total > 0 and self.next is None


@dataclass(frozen=True)
class BookChoice:
    id: int
    label: str
    talmud: bool


def _book_title(book: Book) -> str:
    return book.title or book.name or book.slug.replace("-", " ").title()


def track_title(book: Book) -> str:
    """The book's name, saying which corpus where the Mishna and the Talmud share
    masechet names."""
    title = _book_title(book)
    corpus = book.group.corpus_id
    if corpus == "mishna":
        return f"Mishna {title}"
    if corpus == "talmud":
        return f"Talmud {title}"
    return title


def _unit_key(corpus: str, unit: Unit) -> tuple[int, int, str]:
    # Dapim are numbers; their sequence is not always set
    if corpus == "talmud" and unit.slug.isdigit():
        return (int(unit.slug), 0, unit.slug)
    return (unit.sequence if unit.sequence is not None else 1 << 30, 0, unit.slug)


def _url(corpus: str, book: Book, unit: Unit) -> str:
    group = book.group.slug
    if corpus == "torah":
        return torah.parasha_path(book.slug, unit.slug)
    if corpus == "mishna":
        return mishna.perek_path(group, book.slug, unit.slug)
    if corpus == "talmud":
        return talmud.daf_path(group, book.slug, unit.slug)
    return f"/tanach-study/perakim/{book.slug}/{unit.slug}/"


def _label(corpus: str, book: Book, unit: Unit) -> str:
    name = unit.title if corpus == "torah" and unit.title else unit.slug
    # A daf says which corpus it is; a perek of Mishna does not
    title = _book_title(book) if corpus == "talmud" else track_title(book)
    return f"{title} {_CLASS_WORD.get(corpus, '')} {name}".replace("  ", " ")


def book_classes(book: Book) -> list[TrackClass]:
    """Every class of a book that has a recording, in order."""
    corpus = book.group.corpus_id
    first_recording: dict[int, int] = {}
    for unit_id, recording_id in (
        Recording.objects.filter(part__unit__book=book)
        .exclude(teacher__lname=_TEST_TEACHER)
        .order_by("part__unit_id", "part__sequence", "id")
        .values_list("part__unit_id", "id")
    ):
        first_recording.setdefault(unit_id, recording_id)
    units = sorted(
        Unit.objects.filter(pk__in=first_recording),
        key=lambda unit: _unit_key(corpus, unit),
    )
    return [
        TrackClass(
            unit_id=unit.pk,
            label=_label(corpus, book, unit),
            url=_url(corpus, book, unit),
            recording_id=first_recording[unit.pk],
        )
        for unit in units
    ]


def _classes(track: OwnPaceTrack) -> list[TrackClass]:
    classes = book_classes(track.book)
    ids = [c.unit_id for c in classes]
    start = ids.index(track.first_unit_id) if track.first_unit_id in ids else 0
    end = ids.index(track.last_unit_id) if track.last_unit_id in ids else len(ids) - 1
    return classes[start : end + 1]


def trackable_books() -> list[tuple[str, list[BookChoice]]]:
    """The books a learner can pick, grouped by corpus, for the form."""
    with_classes = set(
        Recording.objects.exclude(teacher__lname=_TEST_TEACHER).values_list(
            "part__unit__book_id", flat=True
        )
    )
    books = (
        Book.objects.filter(pk__in=with_classes)
        .select_related("group")
        .order_by("group__sequence", "sequence", "slug")
    )
    grouped: dict[str, list[BookChoice]] = {key: [] for key, _, _ in CORPORA}
    for book in books:
        corpus = book.group.corpus_id
        if corpus in grouped:
            grouped[corpus].append(
                BookChoice(book.pk, _book_title(book), corpus == "talmud")
            )
    return [(label, grouped[key]) for key, label, _ in CORPORA if grouped[key]]


def _state(track: OwnPaceTrack, learned_units: set[int]) -> TrackState:
    classes = _classes(track)
    remaining = [c for c in classes if c.unit_id not in learned_units]
    title = track_title(track.book)
    if track.first_unit_id is not None and classes:
        prefix = _book_title(track.book) + " "
        title = f"{classes[0].label} to {classes[-1].label.removeprefix(prefix)}"
    return TrackState(
        id=track.pk,
        title=title,
        corpus=track.book.group.corpus_id,
        learned=len(classes) - len(remaining),
        total=len(classes),
        next=remaining[0] if remaining else None,
        started_at=track.started_at,
        finished_at=track.finished_at,
    )


def _learned_since(user: User, track: OwnPaceTrack) -> set[int]:
    return set(
        UnitCompletion.objects.filter(
            user=user, unit__book=track.book_id, completed_at__gte=track.started_at
        ).values_list("unit_id", flat=True)
    )


def tracks_for(user: User) -> list[TrackState]:
    """The learner's tracks, unfinished first, newest first."""
    states = [
        _state(track, _learned_since(user, track))
        for track in OwnPaceTrack.objects.filter(user=user).select_related(
            "book", "book__group"
        )
    ]
    return sorted(states, key=lambda s: s.done)


def start_track(
    user: User,
    book_id: int,
    now: datetime.datetime,
    first_unit_id: int | None = None,
    last_unit_id: int | None = None,
) -> OwnPaceTrack | None:
    """Start learning a book (or a run of its units) at the learner's own pace.
    None when the book has no classes, the run is not in it, or the learner
    already has too many tracks."""
    book = Book.objects.filter(pk=book_id).select_related("group").first()
    if book is None:
        return None
    ids = [c.unit_id for c in book_classes(book)]
    if not ids:
        return None
    if (first_unit_id is None) != (last_unit_id is None):
        return None
    if first_unit_id is not None and last_unit_id is not None:
        if first_unit_id not in ids or last_unit_id not in ids:
            return None
        if ids.index(first_unit_id) > ids.index(last_unit_id):
            first_unit_id, last_unit_id = last_unit_id, first_unit_id
    if OwnPaceTrack.objects.filter(user=user).count() >= MAX_TRACKS:
        return None
    return OwnPaceTrack.objects.create(
        user=user,
        book=book,
        first_unit_id=first_unit_id,
        last_unit_id=last_unit_id,
        started_at=now,
    )


def mark_next_learned(
    user: User, track_id: int, day: datetime.date, now: datetime.datetime
) -> TrackState | None:
    """Mark the track's next class learned. None if the learner has no such track."""
    track = (
        OwnPaceTrack.objects.filter(user=user, pk=track_id)
        .select_related("book", "book__group")
        .first()
    )
    if track is None:
        return None
    state = _state(track, _learned_since(user, track))
    if state.next is None:
        return state
    with transaction.atomic():
        mark_learned(user, state.next.recording_id, day, now)
        state = _state(track, _learned_since(user, track))
        if state.next is None and track.finished_at is None:
            track.finished_at = now
            track.save(update_fields=["finished_at"])
    return _state(track, _learned_since(user, track))


def stop_track(user: User, track_id: int) -> bool:
    """Forget a track. What the learner marked learned stays."""
    deleted, _ = OwnPaceTrack.objects.filter(user=user, pk=track_id).delete()
    return deleted > 0
