"""Tie each video to the perek, mishna, daf or parasha it teaches (spec 20).

Three steps, in order of trust:

1. **Rules on the title.** `Shekalim 5:2 "Seven Trustees" | Jesse Salem |
   Mishna Study` names its masechet, perek and mishna; the rule needs no AI. A
   link is `confirmed` only when the rule is certain and the library has exactly
   one such unit; anything else is `suggested`.
2. **Recordings that already embed a video** (`Recording.video_url`) become
   confirmed links to their own part.
3. **A suggester for Nach lectures.** It sits behind the `Suggester` protocol so
   a provider can be swapped; no provider is called from tests or CI. The
   built-in one reads "Shoftim 6" or "שופטים ו" from the title and stores a
   `suggested` link that a person confirms.

Nothing `suggested` is shown on the site: the pages read `confirmed_videos`.
A `rejected` link stays in the table, so the same guess is never made twice.
"""

import datetime
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from django.db.models import Q

from tssite.library.api import SEFER_NAMES, Book, Part, Unit, gematriya
from tssite.media.models import Recording, Video, VideoLink
from tssite.media.playlists import PLAYLISTS, playlist_kind
from tssite.media.youtube import youtube_id_of

Kind = VideoLink.Kind
Status = VideoLink.Status
By = VideoLink.SuggestedBy

NACH_CORPORA = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")
PARASHA_CORPORA = ("torah", "parasha")
OWN_CHANNEL = "Tanach Study"

_HEBREW_MARKS = re.compile(r"[\u0591-\u05c7\u05f3\u05f4'\"’‘“”]")
_FINAL = str.maketrans("ךםןףץ", "כמנפצ")


def normalize(text: str) -> str:
    """A name to compare on: no spaces, points, geresh or gershayim, no final
    letters; Latin letters lower-cased, doubled letters and a trailing h
    dropped (Sukkah is sukka is suka), kh read as ch."""
    text = unicodedata.normalize("NFKC", text)
    text = _HEBREW_MARKS.sub("", text).translate(_FINAL).lower()
    text = text.replace("kh", "ch")
    text = re.sub(r"[^a-z\u05d0-\u05ea0-9]", "", text)
    text = re.sub(r"([a-z])\1+", r"\1", text)
    return text[:-1] if text.endswith("h") and len(text) > 2 else text


# Spellings in titles that differ from the library's name for a book
ALIASES = {
    "kilayin": "kilayim",
    # English spellings of the sefarim of Nach (the library keeps its own slugs)
    "shoftim": "shofetim",
    "judges": "shofetim",
    "joshua": "yehoshua",
    "isaiah": "yeshayahu",
    "yishayahu": "yeshayahu",
    "jeremiah": "yirmiyahu",
    "ezekiel": "yehezkel",
    "yechezkel": "yehezkel",
    "hosea": "hoshea",
    "joel": "yoel",
    "obadiah": "ovadia",
    "ovadiah": "ovadia",
    "jonah": "yonah",
    "micah": "michah",
    "nachum": "nahum",
    "habakkuk": "habakuk",
    "zephaniah": "sephania",
    "tzefaniah": "sephania",
    "haggai": "hagai",
    "zechariah": "zecharia",
    "malachi": "malachi",
    "psalms": "tehillim",
    "tehilim": "tehillim",
    "proverbs": "mishle",
    "mishlei": "mishle",
    "iyob": "iyov",
    "job": "iyov",
    "eikha": "eichah",
    "lamentations": "eichah",
    "ecclesiastes": "kohelet",
    "nehemiah": "nehemya",
}

_ALIASES = {normalize(spelling): name for spelling, name in ALIASES.items()}


def hebrew_number(text: str) -> int | None:
    """The number a Hebrew numeral names (ו is 6, ט״ו is 15), or None."""
    cleaned = _HEBREW_MARKS.sub("", text).translate(_FINAL)
    return _NUMERALS.get(cleaned)


_NUMERALS: dict[str, int] = {
    _HEBREW_MARKS.sub("", gematriya(number)).translate(_FINAL): number
    for number in range(150, 0, -1)
}


@dataclass(frozen=True)
class Reference:
    """What a title says it is about."""

    kind: str
    name: str
    perek: int | None = None
    mishna: int | None = None
    part: int | None = None
    certain: bool = False


_MISHNA_STUDY = re.compile(
    r"^\s*(?P<name>[^\d:|\"“”]+?)\s+(?P<perek>\d+)\s*:\s*(?P<mishna>\d+)\b"
)
_MISHNA_OTHER = re.compile(
    r"(?:^|[-–|]\s*)(?P<name>[A-Za-z' ]+?)\s+(?P<perek>\d+)\s*:\s*(?P<mishna>\d+)\b"
)
_DAF = re.compile(r"^\s*(?P<name>[A-Za-z' ]+?)\s+(?:daf\s+)?(?P<daf>\d+)[ab]?\b", re.I)
_PARASHA = re.compile(
    r"\bParash(?:at|ah|a)\s+(?P<name>[A-Za-z' ]+?)(?:\s+Part\s+(?P<part>\d+))?"
    r"\s*(?:[-–:|\"“(]|$)",
    re.I,
)
_PARASHA_PLUS = re.compile(
    r"\b(?:Haftara|Misvah|Missva|Rashi|Midrash|Ibn Ezra|Ramban)\s*[-–]\s*"
    r"(?P<name>[A-Za-z' ]+?)\s*(?:[:\-–|]|$)",
    re.I,
)
_HEBREW_PEREK = re.compile(
    r"(?P<name>[\u05d0-\u05ea]+(?: [\u05d0-\u05ea]+)*)\s+(?P<perek>[\u05d0-\u05ea\u05f3\u05f4'\"]+)"
)


def parse_title(title: str) -> Reference | None:
    """The reference a title carries, from the rules in the module docstring."""
    lowered = title.lower()
    match = _MISHNA_STUDY.match(title)
    if match and "mishna study" in lowered:
        return Reference(
            Kind.MISHNA,
            match["name"],
            int(match["perek"]),
            int(match["mishna"]),
            certain=True,
        )
    match = _PARASHA.search(title)
    if match:
        part = int(match["part"]) if match["part"] else None
        return Reference(
            Kind.PARASHA, match["name"], part=part, certain=part is not None
        )
    match = _MISHNA_OTHER.search(title)
    if match:
        return Reference(
            Kind.MISHNA, match["name"], int(match["perek"]), int(match["mishna"])
        )
    if re.search(r"\bdaf\b", lowered):
        match = _DAF.match(title)
        if match:
            return Reference(
                Kind.DAF,
                match["name"],
                int(match["daf"]),
                certain="daf yomi" in lowered,
            )
    match = _PARASHA_PLUS.search(title)
    if match:
        return Reference(Kind.PARASHA, match["name"])
    return None


@dataclass(frozen=True)
class Target:
    unit: Unit
    part: Part | None = None


@dataclass
class Library:
    """The books the titles are matched against, read once per run."""

    by_corpus: dict[str, dict[str, list[Book]]] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Library":
        index: dict[str, dict[str, list[Book]]] = {}
        for book in Book.objects.select_related("group"):
            names = {normalize(book.slug), normalize(book.title or "")}
            hebrew = SEFER_NAMES.get(book.slug)
            if hebrew:
                names.add(normalize(hebrew))
            for name in names - {""}:
                index.setdefault(book.group.corpus_id, {}).setdefault(name, []).append(
                    book
                )
        return cls(index)

    def books(self, corpora: Iterable[str], name: str) -> list[Book]:
        key = normalize(name)
        key = normalize(_ALIASES.get(key, key))
        found: dict[int, Book] = {}
        for corpus in corpora:
            for book in self.by_corpus.get(corpus, {}).get(key, []):
                found[book.pk] = book
        return list(found.values())


def resolve(reference: Reference, library: Library) -> list[Target]:
    """The unit (and part) a reference points at. More than one target means the
    reference is ambiguous."""
    if reference.kind == Kind.MISHNA:
        books = library.books(("mishna",), reference.name)
    elif reference.kind == Kind.DAF:
        books = library.books(("talmud",), reference.name)
    elif reference.kind == Kind.PARASHA:
        return _parasha_targets(reference)
    else:
        books = library.books(NACH_CORPORA, reference.name) or library.books(
            NACH_CORPORA, reference.name.split()[-1]
        )
    targets: list[Target] = []
    for book in books:
        unit = book.units.filter(slug=str(reference.perek)).first()
        if unit is None:
            continue
        part = None
        if reference.kind == Kind.MISHNA and reference.mishna is not None:
            part = unit.parts.filter(slug=str(reference.mishna)).first()
        targets.append(Target(unit, part))
    return targets


def _parasha_targets(reference: Reference) -> list[Target]:
    key = normalize(reference.name)
    units = Unit.objects.filter(book__group__corpus_id__in=PARASHA_CORPORA)
    targets: list[Target] = []
    for unit in units.select_related("book"):
        if key in {normalize(unit.slug), normalize(unit.title or "")} - {""}:
            part = None
            if reference.part is not None:
                part = unit.parts.filter(slug=str(reference.part)).first()
            targets.append(Target(unit, part))
    return targets


def nach_reference(title: str) -> Reference | None:
    """ "Shoftim 6" or "שופטים ו" anywhere in a title (for the Nach suggester)."""
    for match in re.finditer(
        r"(?P<name>[A-Za-z']+(?: [A-Za-z']+)?)\s+(?P<perek>\d{1,3})\b", title
    ):
        return Reference(
            Kind.PEREK, match["name"].split("|")[-1].strip(), int(match["perek"])
        )
    for match in _HEBREW_PEREK.finditer(title):
        number = hebrew_number(match["perek"])
        if number is not None:
            return Reference(Kind.PEREK, match["name"], number)
    return None


@dataclass(frozen=True)
class MapReport:
    confirmed: int = 0
    suggested: int = 0
    unresolved: int = 0
    skipped: int = 0

    def __add__(self, other: "MapReport") -> "MapReport":
        return MapReport(
            self.confirmed + other.confirmed,
            self.suggested + other.suggested,
            self.unresolved + other.unresolved,
            self.skipped + other.skipped,
        )

    def line(self) -> str:
        return (
            f"{self.confirmed} confirmed by rule, {self.suggested} suggested for a"
            f" person, {self.unresolved} with no matching unit, {self.skipped}"
            " already linked"
        )


def _already(video: Video, target: Target, kind: str) -> bool:
    return VideoLink.objects.filter(video=video, unit=target.unit, kind=kind).exists()


def _save(
    video: Video,
    target: Target,
    kind: str,
    status: str,
    by: str,
    confidence: float | None,
) -> None:
    VideoLink.objects.create(
        video=video,
        unit=target.unit,
        part=target.part,
        kind=kind,
        status=status,
        suggested_by=by,
        confidence=confidence,
    )


def map_videos(videos: Iterable[Video], *, auto_confirm: bool = True) -> MapReport:
    """Apply the title rules (and the playlists' kinds) to `videos`.

    `auto_confirm=False` makes every link a suggestion (decision D-31: no
    automatic publishing on Shabbat)."""
    library = Library.load()
    report = MapReport()
    for video in videos:
        reference = parse_title(video.title)
        if reference is None:
            report += _event_link(video, auto_confirm)
            continue
        targets = resolve(reference, library)
        if not targets:
            report += MapReport(unresolved=1)
            continue
        certain = reference.certain and len(targets) == 1 and auto_confirm
        status = Status.CONFIRMED if certain else Status.SUGGESTED
        for target in targets:
            if _already(video, target, reference.kind):
                report += MapReport(skipped=1)
                continue
            _save(
                video,
                target,
                reference.kind,
                status,
                By.TITLE_RULE,
                1.0 if certain else 0.6,
            )
            report += MapReport(confirmed=int(certain), suggested=int(not certain))
    return report


def _event_link(video: Video, auto_confirm: bool) -> MapReport:
    """A video of an event playlist is an event, with no perek to point at."""
    if playlist_kind(list(video.playlist_ids)) != Kind.EVENT:
        return MapReport()
    if VideoLink.objects.filter(video=video, kind=Kind.EVENT).exists():
        return MapReport(skipped=1)
    status = Status.CONFIRMED if auto_confirm else Status.SUGGESTED
    VideoLink.objects.create(
        video=video, kind=Kind.EVENT, status=status, suggested_by=By.TITLE_RULE
    )
    return MapReport(confirmed=int(auto_confirm), suggested=int(not auto_confirm))


def link_known_recordings() -> MapReport:
    """Every `Recording.video_url` that is a YouTube link becomes a confirmed
    link from that video to the recording's part (a stub `Video` is made when
    the sync has not seen it yet)."""
    report = MapReport()
    recordings = (
        Recording.objects.exclude(video_url__isnull=True)
        .exclude(video_url="")
        .select_related("part__unit__book__group")
    )
    for recording in recordings:
        video_id = youtube_id_of(recording.video_url or "")
        if not video_id:
            continue
        video, _ = Video.objects.get_or_create(youtube_id=video_id)
        part = recording.part
        target = Target(part.unit, part if part.slug else None)
        corpus = part.unit.book.group.corpus_id
        kind = {"mishna": Kind.MISHNA, "talmud": Kind.DAF}.get(
            corpus, Kind.PARASHA if corpus in PARASHA_CORPORA else Kind.PEREK
        )
        if _already(video, target, kind):
            report += MapReport(skipped=1)
            continue
        _save(video, target, kind, Status.CONFIRMED, By.STAFF, None)
        report += MapReport(confirmed=1)
    return report


@dataclass(frozen=True)
class Suggestion:
    kind: str
    name: str
    perek: int
    confidence: float


class Suggester(Protocol):
    """Something that guesses which perek a Nach lecture is about."""

    name: str

    def suggest(
        self, title: str, description: str, playlists: Sequence[str]
    ) -> Suggestion | None: ...

    def cost_estimate(self, count: int) -> float:
        """Dollars to run `count` videos (0 for a provider with no cost)."""
        ...


class TitleSuggester:
    """No AI: reads "Shoftim 6" or "שופטים ו" from the title."""

    name = "title"

    def suggest(
        self, title: str, description: str, playlists: Sequence[str]
    ) -> Suggestion | None:
        reference = nach_reference(title)
        if reference is None or reference.perek is None:
            return None
        return Suggestion(Kind.PEREK, reference.name, reference.perek, 0.6)

    def cost_estimate(self, count: int) -> float:
        return 0.0


def suggest_links(
    videos: Iterable[Video],
    suggester: Suggester,
    *,
    limit: int | None = None,
    dry_run: bool = False,
) -> MapReport:
    """Store `suggested` links for videos that have none yet. Never confirms."""
    library = Library.load()
    report = MapReport()
    done = 0
    for video in videos:
        if limit is not None and done >= limit:
            break
        if video.links.exists():
            continue
        done += 1
        suggestion = suggester.suggest(video.title, video.description, [])
        if suggestion is None:
            report += MapReport(unresolved=1)
            continue
        reference = Reference(suggestion.kind, suggestion.name, suggestion.perek)
        targets = resolve(reference, library)
        if not targets:
            report += MapReport(unresolved=1)
            continue
        for target in targets:
            if dry_run:
                report += MapReport(suggested=1)
                continue
            _save(
                video,
                target,
                Kind.PEREK,
                Status.SUGGESTED,
                By.TITLE_RULE if suggester.name == "title" else By.AI,
                suggestion.confidence,
            )
            report += MapReport(suggested=1)
    return report


def confirmed_videos(unit_id: int, part_id: int | None = None) -> list[Video]:
    """The videos to show for a perek (or one of its parts): confirmed links
    only, our own channel first, then the newest."""
    query = Q(links__unit_id=unit_id)
    if part_id is not None:
        query &= Q(links__part_id=part_id) | Q(links__part__isnull=True)
    videos = Video.objects.filter(
        query, links__status=Status.CONFIRMED, embeddable=True
    ).distinct()
    return sorted(
        videos,
        key=lambda v: (
            v.channel != OWN_CHANNEL,
            -(v.published_at.timestamp() if v.published_at else 0),
            v.pk,
        ),
    )


@dataclass(frozen=True)
class VideoCard:
    """A confirmed video as the pages show it. The page loads nothing from
    YouTube until the learner presses play (`thumbnail` is the only request)."""

    youtube_id: str
    title: str
    channel: str
    own: bool
    duration_seconds: int | None
    published_at: datetime.datetime | None

    @property
    def watch_url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.youtube_id}"

    @property
    def short_url(self) -> str:
        return f"https://youtu.be/{self.youtube_id}"

    @property
    def thumbnail(self) -> str:
        return f"https://i.ytimg.com/vi/{self.youtube_id}/hqdefault.jpg"

    @property
    def duration(self) -> str:
        if not self.duration_seconds:
            return ""
        minutes, seconds = divmod(self.duration_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return (
            f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
        )


def _card(video: Video) -> VideoCard:
    return VideoCard(
        youtube_id=video.youtube_id,
        title=video.title,
        channel=video.channel,
        own=video.channel == OWN_CHANNEL,
        duration_seconds=video.duration_seconds,
        published_at=video.published_at,
    )


def _ordered(videos: Iterable[Video]) -> list[VideoCard]:
    """Tanach Study's own channel first (Sephardic teachers are on it), then the
    newest."""
    return [
        _card(v)
        for v in sorted(
            videos,
            key=lambda v: (
                v.channel != OWN_CHANNEL,
                -(v.published_at.timestamp() if v.published_at else 0),
                v.pk,
            ),
        )
    ]


def videos_for_unit(unit_id: int, part_id: int | None = None) -> list[VideoCard]:
    return [_card(v) for v in confirmed_videos(unit_id, part_id)]


def videos_for_perek(
    corpora: Sequence[str], book_slug: str, unit_slug: str, part_slug: str | None = None
) -> list[VideoCard]:
    """The confirmed videos of the perek at (book, unit) in the given corpora."""
    unit = Unit.objects.filter(
        book__group__corpus_id__in=corpora, book__slug=book_slug, slug=unit_slug
    ).first()
    if unit is None:
        return []
    part_id = None
    if part_slug:
        part = unit.parts.filter(slug=part_slug).first()
        part_id = part.pk if part else None
    return videos_for_unit(unit.pk, part_id)


def videos_for_units(unit_ids: Iterable[int]) -> dict[int, list[VideoCard]]:
    """Confirmed videos for several perakim at once (Today, messages)."""
    wanted = list(unit_ids)
    found: dict[int, list[Video]] = {}
    links = VideoLink.objects.filter(
        unit_id__in=wanted, status=Status.CONFIRMED, video__embeddable=True
    ).select_related("video")
    for link in links:
        if link.unit_id is not None:
            found.setdefault(link.unit_id, []).append(link.video)
    return {
        unit: _ordered({v.pk: v for v in videos}.values())
        for unit, videos in found.items()
    }


@dataclass(frozen=True)
class VideoGroup:
    title: str
    kind: str
    videos: list[VideoCard]


def event_groups() -> list[VideoGroup]:
    """Confirmed event videos grouped by the playlist they sit in, newest
    playlist first (events, siyumim, 17 Tamuz learning days, guest speakers)."""
    videos = list(
        Video.objects.filter(
            links__kind=Kind.EVENT, links__status=Status.CONFIRMED, embeddable=True
        ).distinct()
    )
    groups: list[VideoGroup] = []
    for playlist in PLAYLISTS:
        if playlist.kind != Kind.EVENT:
            continue
        members = [v for v in videos if playlist.playlist_id in v.playlist_ids]
        if members:
            cards = sorted(
                _ordered(members),
                key=lambda c: -(c.published_at.timestamp() if c.published_at else 0),
            )
            groups.append(VideoGroup(playlist.title, Kind.EVENT, cards))
    groups.sort(
        key=lambda g: -max(
            (c.published_at.timestamp() for c in g.videos if c.published_at), default=0
        )
    )
    return groups


def library_groups() -> list[VideoGroup]:
    """Every confirmed video, by what it teaches (Nach, Mishna, Parasha, Daf,
    events)."""
    labels = {
        Kind.PEREK: "Nach",
        Kind.MISHNA: "Mishna",
        Kind.PARASHA: "Parasha",
        Kind.DAF: "Daf Yomi",
        Kind.EVENT: "Events and siyumim",
    }
    groups: list[VideoGroup] = []
    for kind, label in labels.items():
        videos = Video.objects.filter(
            links__kind=kind, links__status=Status.CONFIRMED, embeddable=True
        ).distinct()
        cards = _ordered(videos)
        if cards:
            groups.append(VideoGroup(label, kind, cards))
    return groups
