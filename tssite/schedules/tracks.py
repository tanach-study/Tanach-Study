"""What a schedule can walk through: the tracks, and the programs they belong to.

A track is either a list of units walked from the schedule's start date
(`per_day` a learning day, skipping Shabbat and yom tov), or calendar-driven:
the daily parasha, Mishna Yomit and Daf Yomi read the calendar and ignore the
start date (`day_plan`). The keys are stored on `Schedule.track`, so they must
not change once used: "nach", "neviim", "ketuvim", "tehillim", "shnayim",
"emunah", "sefer:<slug>", "parasha-plus:<track>", and the calendar tracks the
later modules add ("parasha-daily", "mishna-year", "mishna-yomit",
"mishna-own", "daf-yomi", "talmud-own:<masechet>").
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from tssite.catalog.api import TrackUnit, catalog, talmud, track_units
from tssite.schedules.days import DayPlan

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")
SEFER_PREFIX = "sefer:"
PARASHA_PLUS_PREFIX = "parasha-plus:"
TALMUD_OWN_PREFIX = "talmud-own:"

UnitKind = Literal["perek", "parasha-part", "mishna", "daf", "mizmor", "episode"]
DayPlanner = Callable[[datetime.date, str], DayPlan]


@dataclass(frozen=True)
class Program:
    """A Tanach Study program, with its colour and Hebrew name (brand guide)."""

    key: str
    name: str
    hebrew: str
    colour: str
    # The order Today lists a learner's schedules in: Nach, parasha, mishna, daf
    order: int


PROGRAMS: tuple[Program, ...] = (
    Program("tanach", "Tanach", "תנ״ך", "#00748D", 0),
    Program("sefer", "One sefer", "ספר", "#2E6DB4", 0),
    Program("tehillim", "Tehillim", "תהילים", "#6B3A8C", 0),
    Program("parasha", "Parasha", "פרשה", "#2E6B4F", 1),
    Program("parasha-plus", "Parasha Plus", "פרשה פלוס", "#2E6B4F", 1),
    Program("mishna", "Mishna", "משנה", "#A4343A", 2),
    Program("talmud", "Talmud", "תלמוד", "#B8741A", 3),
    Program("emunah", "Emunah", "אמונה", "#C9554F", 4),
)
_PROGRAMS = {program.key: program for program in PROGRAMS}
ENDORSEMENT = "a Tanach Study program"


def get_program(key: str) -> Program:
    return _PROGRAMS.get(key, PROGRAMS[0])


@dataclass(frozen=True)
class Track:
    key: str
    name: str
    hebrew: str
    description: str
    divisions: tuple[str, ...]
    book: str | None = None
    program: str = "tanach"
    unit_kind: UnitKind = "perek"
    default_per_day: int = 1
    # Only this group of the corpora (a Parasha Plus track: Rashi, Ramban...)
    group: str | None = None
    # Read from the calendar rather than walked from a start date
    day_plan: DayPlanner | None = None
    # Where the steps come from, if not the perakim of `divisions`
    unit_source: Callable[[], list[TrackUnit]] | None = None
    # Whether a learner can start it as their own schedule (calendar-driven
    # tracks are followed instead)
    personal: bool = True
    note: str = ""
    # A track behind a setting (the Chidon track, CHIDON_TRACK_ENABLED): hidden
    # from every list and lookup while this returns False
    enabled: Callable[[], bool] | None = None

    @property
    def is_enabled(self) -> bool:
        return self.enabled is None or self.enabled()

    @property
    def calendar_driven(self) -> bool:
        return self.day_plan is not None

    @property
    def colour(self) -> str:
        return get_program(self.program).colour

    @property
    def program_hebrew(self) -> str:
        return get_program(self.program).hebrew

    def units(self) -> list[TrackUnit]:
        if self.unit_source is not None:
            return self.unit_source()
        return track_units(self.divisions, self.book, self.group)


TRACKS: tuple[Track, ...] = (
    Track(
        "nach",
        "All of Nach",
        "נביאים וכתובים",
        "Every perek of Neviim and Ketuvim, in the order Tanach Study teaches them.",
        NACH,
    ),
    Track(
        "neviim",
        "Neviim",
        "נביאים",
        "From Yehoshua through Trei Asar.",
        ("neviim_rishonim", "neviim_aharonim", "tere_assar"),
    ),
    Track(
        "ketuvim",
        "Ketuvim",
        "כתובים",
        "Every perek of Ketuvim, in the order Tanach Study teaches them.",
        ("ketuvim",),
    ),
    Track(
        "tehillim",
        "Tehillim",
        "תהלים",
        "All 150 perakim of Tehillim.",
        ("ketuvim",),
        "tehillim",
        program="tehillim",
        unit_kind="mizmor",
    ),
    Track(
        "shnayim",
        "Two a day (with the WhatsApp group)",
        "שניים ליום",
        "Two perakim of Nach each learning day, the schedule of the Tanach Study "
        "WhatsApp group.",
        NACH,
        default_per_day=2,
        # Followed as the featured schedule, so everyone is on the same perek
        personal=False,
    ),
    Track(
        "emunah",
        "Emunah",
        "אמונה",
        "The Emunah Study classes in order.",
        ("emunah",),
        program="emunah",
        unit_kind="episode",
        # The Emunah Study classes are pages, not catalog recordings, yet
        personal=False,
        note="Coming soon: the Emunah Study classes are not in the catalog yet.",
    ),
)

_BY_KEY = {track.key: track for track in TRACKS}
# Calendar-driven tracks, added by the modules that know their calendar
_CALENDAR_TRACKS: dict[str, Track] = {}


def register(track: Track) -> Track:
    """Add a track (the parasha, mishna and daf modules call this)."""
    _CALENDAR_TRACKS[track.key] = track
    return track


def unregister(key: str) -> None:
    """Remove a registered track (for tests)."""
    _CALENDAR_TRACKS.pop(key, None)


def all_tracks() -> list[Track]:
    """Every fixed track, in the order the pages list them."""
    return [
        *TRACKS,
        *(track for track in _CALENDAR_TRACKS.values() if track.is_enabled),
    ]


def sefarim() -> list[tuple[str, str]]:
    """(slug, title) of every sefer of Nach that has classes, in order."""
    return [
        (slug, title or slug.replace("_", " ").title())
        for slug, title in catalog.nach_sefer_titles()
    ]


def parasha_plus_tracks() -> list[tuple[str, str]]:
    """(slug, title) of every Parasha Plus track (Rashi, Ramban...) with classes."""
    return catalog.group_titles("parasha")


def get_track(key: str) -> Track | None:
    """The track stored as `key`, or None if there is no such track."""
    track = _BY_KEY.get(key) or _CALENDAR_TRACKS.get(key)
    if track is not None:
        return track if track.is_enabled else None
    if key.startswith(SEFER_PREFIX):
        slug = key.removeprefix(SEFER_PREFIX)
        for sefer, title in sefarim():
            if sefer == slug:
                return Track(
                    key,
                    title,
                    "",
                    f"Every perek of {title}.",
                    NACH,
                    slug,
                    program="sefer",
                )
    if key.startswith(PARASHA_PLUS_PREFIX):
        slug = key.removeprefix(PARASHA_PLUS_PREFIX)
        for group, title in parasha_plus_tracks():
            if group == slug:
                return Track(
                    key,
                    f"Parasha Plus: {title}",
                    "פרשה פלוס",
                    f"Every {title} class of Parasha Plus, in order.",
                    ("parasha",),
                    program="parasha-plus",
                    unit_kind="parasha-part",
                    group=slug,
                )
    if key.startswith(TALMUD_OWN_PREFIX):
        masechet = talmud.masechet_of(key.removeprefix(TALMUD_OWN_PREFIX))
        if masechet is not None:
            slug = masechet.slug
            return Track(
                key,
                f"Talmud: {masechet.title}",
                f"מסכת {masechet.hebrew}",
                f"Masechet {masechet.title} at your own pace, a daf at a time.",
                ("talmud",),
                program="talmud",
                unit_kind="daf",
                unit_source=lambda: talmud.masechet_units(slug),
            )
    return None


def talmud_own_tracks() -> list[tuple[str, str]]:
    """(key, title) of every masechet with recordings, for own-pace Talmud."""
    return [
        (f"{TALMUD_OWN_PREFIX}{m.slug}", m.title) for m in talmud.recorded_masechtot()
    ]
